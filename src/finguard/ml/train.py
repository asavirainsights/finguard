"""Trains the five models, picks one on validation data only, and registers it."""
from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime

import joblib
import numpy as np
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_recall_curve

from finguard.config import Settings
from finguard.ml.data import DOMAINS, FEATURES, Dataset, load_dataset, split_boundaries
from finguard.ml.evaluate import best_f1_threshold, bootstrap_ci, evaluate, recall_threshold
from finguard.ml.models import MODEL_NAMES, FraudModel
from finguard.ml.score import Scorer, current_path, score_new
from finguard.storage.warehouse import DuckDBWarehouse, sql

log = logging.getLogger("finguard.ml")


def calibrate(scores: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Platt scaling on the validation period."""
    s = np.clip(scores, 1e-7, 1 - 1e-7)
    fit = LogisticRegression(C=1e6, max_iter=1000).fit(np.log(s / (1 - s)).reshape(-1, 1), y)
    return float(fit.coef_[0, 0]), float(fit.intercept_[0])


def build_scorer(model: FraudModel, train: Dataset, val: Dataset, boundaries: dict, medium_recall: float, version: str = "adhoc") -> Scorer:
    a, b = calibrate(model.scores(val.X), val.y)
    scorer = Scorer(model, a, b, 0.0, 1.0, np.nanmedian(train.X, axis=0), boundaries, version)
    p = scorer.probability(val.X)
    scorer.high = best_f1_threshold(val.y, p)
    scorer.medium = min(recall_threshold(val.y, p, medium_recall), scorer.high * 0.5)
    return scorer


def compare(data: Dataset, seed: int) -> tuple[dict, dict]:
    train, val, test = (data.part(s) for s in ("train", "validation", "test"))
    results, fitted = {}, {}
    for name in MODEL_NAMES:
        t0 = time.perf_counter()
        model = FraudModel(name, seed).fit(train.X, train.y, train.weight)
        fit_s = time.perf_counter() - t0
        p_val, t0 = model.scores(val.X), time.perf_counter()
        p_test = model.scores(test.X)
        predict_s = time.perf_counter() - t0
        cut = best_f1_threshold(val.y, p_val)
        curve = precision_recall_curve(test.y, p_test)
        pick = np.unique(np.linspace(0, len(curve[0]) - 1, 200).astype(int))
        results[name] = {
            "fit_seconds": fit_s, "microseconds_per_transaction": 1e6 * predict_s / len(test.y),
            "validation": evaluate(val.y, p_val, cut), "test": evaluate(test.y, p_test, cut),
            "test_pr_auc_ci": bootstrap_ci(test.y, p_test, average_precision_score, 100),
            "by_domain": {d: evaluate(test.y[test.domain == d], p_test[test.domain == d], cut) for d in DOMAINS if (test.domain == d).any()},
            "pr_curve": {"precision": curve[0][pick].round(4).tolist(), "recall": curve[1][pick].round(4).tolist()},
        }
        fitted[name] = model
        log.info("%s: validation PR-AUC %.3f, test PR-AUC %.3f, F1 %.3f (%.0fs)", name, results[name]["validation"]["pr_auc"],
                 results[name]["test"]["pr_auc"], results[name]["test"]["f1"], fit_s)
    return results, fitted


def train_and_register(settings: Settings) -> dict:
    cfg = settings["ml"]
    warehouse = DuckDBWarehouse(settings)
    with warehouse.connect() as con:
        boundaries = split_boundaries(con, settings)
        data = load_dataset(con, settings, boundaries)
    counts = {s: {d: {"rows": int((m := (data.split == s) & (data.domain == d)).sum()), "frauds": int(data.y[m].sum())} for d in DOMAINS}
              for s in ("train", "validation", "test")}
    results, fitted = compare(data, cfg["seed"])
    best = max(results, key=lambda n: results[n]["validation"]["pr_auc"])
    train, val, test = (data.part(s) for s in ("train", "validation", "test"))
    del data
    version = f"{best}-{datetime.now(UTC):%Y%m%d%H%M%S}"
    scorer = build_scorer(fitted[best], train, val, boundaries, cfg["medium_recall_target"], version)

    p = scorer.probability(test.X)
    rng = np.random.default_rng(cfg["seed"])
    pick = np.concatenate([np.flatnonzero(test.y == 1), rng.choice(np.flatnonzero(test.y == 0), min(15_000, int((test.y == 0).sum())), replace=False)])
    importance = permutation_importance(scorer.model.model, test.X[pick], test.y[pick], scoring="average_precision", n_repeats=3, random_state=0)
    edges = np.linspace(0, 1, 11)
    bins = np.clip(np.digitize(p, edges) - 1, 0, 9)
    card = {
        "version": version, "selected_model": best, "selection_rule": "highest PR-AUC on the validation period",
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"), "seed": cfg["seed"], "features": FEATURES,
        "split_boundaries": {d: [str(t) for t in v] for d, v in boundaries.items()}, "rows": counts,
        "thresholds": {"medium": scorer.medium, "high": scorer.high}, "models": results,
        "registered_test": evaluate(test.y, p, scorer.high),
        "registered_test_medium_or_high": evaluate(test.y, p, scorer.medium),
        "registered_test_by_domain": {d: evaluate(test.y[test.domain == d], p[test.domain == d], scorer.high) for d in DOMAINS if (test.domain == d).any()},
        "importance": sorted(({"feature": f, "pr_auc_drop": float(m), "std": float(s)} for f, m, s in
                              zip(FEATURES, importance.importances_mean, importance.importances_std, strict=True)), key=lambda r: -r["pr_auc_drop"]),
        "calibration": [{"bin": f"{edges[i]:.1f}-{edges[i + 1]:.1f}", "rows": int((bins == i).sum()), "mean_probability": float(p[bins == i].mean()),
                         "observed_fraud_rate": float(test.y[bins == i].mean())} for i in range(10) if (bins == i).any()],
    }
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(scorer, settings.models_dir / f"{version}.joblib", compress=3)
    (settings.models_dir / f"{version}.json").write_text(json.dumps(card, indent=1))
    current_path(settings).write_text(json.dumps({"version": version, "file": f"{version}.joblib", "card": f"{version}.json"}))
    with warehouse.connect() as con:
        t0 = time.perf_counter()
        alerts = score_new(con, settings)
        con.execute("BEGIN")
        con.execute(sql("gold_marts"))
        con.execute("COMMIT")
    log.info("registered %s, %d alerts, history scored in %.0fs", version, alerts, time.perf_counter() - t0)
    return card
