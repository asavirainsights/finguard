"""Model registry access, scoring, and alert generation."""
from __future__ import annotations

import json
from dataclasses import dataclass

import joblib
import numpy as np
import pyarrow as pa

from finguard.config import Settings
from finguard.ml import explain
from finguard.ml.data import FEATURES, split_case
from finguard.ml.models import FraudModel


@dataclass
class Scorer:
    """A model, its Platt calibration, risk thresholds and the split boundaries it was trained with."""
    model: FraudModel
    a: float
    b: float
    medium: float
    high: float
    typical: np.ndarray
    boundaries: dict
    version: str

    def probability(self, X: np.ndarray) -> np.ndarray:
        s = np.clip(self.model.scores(X), 1e-7, 1 - 1e-7)
        z = np.log(s / (1 - s)) * self.a + self.b
        return 1 / (1 + np.exp(-z))

    def category(self, p: np.ndarray) -> np.ndarray:
        return np.where(p >= self.high, "High", np.where(p >= self.medium, "Medium", "Low"))

    def risk_score(self, p: np.ndarray) -> np.ndarray:
        """0-100, piecewise linear so that 40 is always the Medium and 70 the High threshold."""
        return np.round(np.interp(p, [0, self.medium, self.high, 1], [0, 40, 70, 100])).astype(int)


def current_path(settings: Settings):
    return settings.models_dir / "current.json"


def load_current(settings: Settings) -> Scorer | None:
    pointer = current_path(settings)
    if not pointer.exists():
        return None
    # Artefacts are only ever written by this project's own training step.
    return joblib.load(settings.models_dir / json.loads(pointer.read_text())["file"])


def score_new(con, settings: Settings, on_step=lambda name: None, chunk: int = 150_000) -> int:
    """Scores every transaction without a score from the current model. Returns new High alerts."""
    scorer = load_current(settings)
    if scorer is None:
        return 0
    cols = ", ".join(f"x.{c}" for c in FEATURES)
    con.execute("DELETE FROM transaction_scores WHERE model_version <> ?", [scorer.version])
    con.execute("DELETE FROM fact_fraud_alerts WHERE model_version <> ?", [scorer.version])
    con.execute(f"""CREATE OR REPLACE TEMP TABLE todo AS
        SELECT f.transaction_key, {split_case(scorer.boundaries)} AS split, (row_number() OVER ()) // {chunk} AS part
        FROM fact_transactions f ANTI JOIN transaction_scores s USING (transaction_key)""")
    parts = [r[0] for r in con.execute("SELECT DISTINCT part FROM todo ORDER BY part").fetchall()]
    total = 0
    on_step("score.before_write")
    for part in parts:
        rows = con.sql(f"""SELECT t.transaction_key, t.split, {cols} FROM todo t JOIN transaction_features x USING (transaction_key)
                           WHERE t.part = {part}""").to_arrow_table()
        X = np.column_stack([rows[c].to_numpy(zero_copy_only=False).astype(np.float32) for c in FEATURES])
        p = scorer.probability(X)
        category = scorer.category(p)
        risk = scorer.risk_score(p)
        scores = pa.table({"transaction_key": rows["transaction_key"], "data_split": rows["split"], "p": pa.array(p.astype(np.float32)),
                           "risk": pa.array(risk), "category": pa.array(category.astype(str))})
        high = np.flatnonzero(category == "High")
        why = explain.reasons(scorer.model, X[high], scorer.typical)
        alerts = pa.table({"transaction_key": rows["transaction_key"].take(pa.array(high, pa.int64())),
                           **{f"reason_{i + 1}": pa.array([w[i] for w in why], pa.string()) for i in range(3)}})
        con.register("scores_in", scores)
        con.register("alerts_in", alerts)
        con.execute("BEGIN")
        con.execute("INSERT INTO transaction_scores SELECT transaction_key, ?, data_split, p, risk, category FROM scores_in", [scorer.version])
        con.execute("""INSERT INTO fact_fraud_alerts
            SELECT skey('alert|' || f.transaction_id), f.transaction_key, f.customer_key, f.merchant_key, f.time_key, f.event_ts, f.amount,
                   s.p, s.risk, s.category, a.reason_1, a.reason_2, a.reason_3, ?, s.data_split
            FROM alerts_in a JOIN scores_in s USING (transaction_key) JOIN fact_transactions f USING (transaction_key)""", [scorer.version])
        con.execute("COMMIT")
        con.unregister("scores_in")
        con.unregister("alerts_in")
        total += len(high)
    con.execute("DROP TABLE IF EXISTS temp.todo")
    return total
