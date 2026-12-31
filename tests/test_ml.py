import shutil

import numpy as np
import pytest

from finguard.ml import explain
from finguard.ml.data import FEATURES, load_dataset, split_boundaries
from finguard.ml.evaluate import at_threshold, best_f1_threshold, recall_threshold
from finguard.ml.models import MODEL_NAMES, FraudModel
from finguard.ml.score import load_current, score_new
from finguard.orchestration.runner import Pipeline

from conftest import make_settings


@pytest.fixture(scope="module")
def con(trained):
    c = Pipeline(trained[0]).warehouse.connect(read_only=True)
    yield c
    c.close()


def one(con, q):
    return con.execute(q).fetchall()[0][0]


def test_split_is_chronological_and_disjoint(con, trained):
    settings = trained[0]
    data = load_dataset(con, settings, split_boundaries(con, settings))
    for d in np.unique(data.domain):
        m = data.domain == d
        if m.sum() < 100:
            continue
        train, val, test = (data.ts[m & (data.split == s)] for s in ("train", "validation", "test"))
        assert train.max() < val.min() and val.max() < test.min()


def test_labels_are_not_features():
    assert not any("fraud" in f or "label" in f for f in FEATURES)


def test_all_models_are_compared(trained):
    models = trained[1]["models"]
    assert set(models) == set(MODEL_NAMES)
    for m in models.values():
        t = m["test"]
        assert t["tp"] + t["fp"] + t["fn"] + t["tn"] == t["rows"]
        assert 0 <= t["pr_auc"] <= 1


def test_best_model_was_chosen_on_validation_and_beats_chance(trained):
    card = trained[1]
    best = max(card["models"], key=lambda n: card["models"][n]["validation"]["pr_auc"])
    assert card["selected_model"] == best
    assert card["registered_test"]["pr_auc"] > 10 * card["registered_test"]["base_rate"]


def test_scores_cover_every_transaction_once(con):
    n = one(con, "SELECT count(*) FROM fact_transactions")
    assert one(con, "SELECT count(*) FROM transaction_scores") == n == one(con, "SELECT count(DISTINCT transaction_key) FROM transaction_scores")
    assert one(con, "SELECT count(*) FROM transaction_scores WHERE fraud_probability NOT BETWEEN 0 AND 1 OR risk_score NOT BETWEEN 0 AND 100") == 0


def test_risk_categories_follow_probability(con):
    low, medium, high = (con.execute(f"SELECT min(fraud_probability), max(fraud_probability), min(risk_score), max(risk_score) FROM transaction_scores WHERE risk_category='{c}'").fetchall()[0]
                         for c in ("Low", "Medium", "High"))
    assert low[1] <= medium[0] and medium[1] <= high[0]
    assert low[3] <= 40 <= medium[2] and medium[3] <= 70 <= high[2]


def test_every_alert_has_a_reason_and_is_high_risk(con):
    assert one(con, "SELECT count(*) FROM fact_fraud_alerts") == one(con, "SELECT count(*) FROM transaction_scores WHERE risk_category='High'") > 0
    assert one(con, "SELECT count(*) FROM fact_fraud_alerts WHERE reason_1 IS NULL") == 0


def test_labels_and_predictions_are_separate_columns(con):
    fact = {r[0] for r in con.execute("DESCRIBE fact_transactions").fetchall()}
    alert = {r[0] for r in con.execute("DESCRIBE fact_fraud_alerts").fetchall()}
    assert "is_fraud_label" in fact and "fraud_probability" not in fact
    assert "is_fraud_label" not in alert


def test_scoring_is_idempotent_and_deterministic(trained, tmp_path):
    settings = make_settings(tmp_path)
    shutil.copytree(trained[0].data_dir, settings.data_dir, dirs_exist_ok=True)
    with Pipeline(settings).warehouse.connect() as c:
        before = c.execute("SELECT transaction_key, risk_score FROM transaction_scores ORDER BY 1").fetchall()
        assert score_new(c, settings) == 0
        c.execute("DELETE FROM transaction_scores WHERE transaction_key % 3 = 0")
        c.execute("DELETE FROM fact_fraud_alerts WHERE transaction_key % 3 = 0")
        score_new(c, settings)
        assert c.execute("SELECT transaction_key, risk_score FROM transaction_scores ORDER BY 1").fetchall() == before


def test_threshold_helpers():
    y, p = np.array([0, 0, 1, 0, 1, 1]), np.array([.1, .2, .3, .4, .8, .9])
    assert at_threshold(y, p, 0.8) == pytest.approx(dict(precision=1, recall=2 / 3, f1=.8, tp=2, fp=0, fn=1, tn=3))
    assert best_f1_threshold(y, p) == pytest.approx(0.3)
    assert recall_threshold(y, p, 1.0) == pytest.approx(0.3)


def test_reason_exists_for_every_feature():
    assert {f for f in FEATURES if not f.startswith("src_")} == set(explain.REASONS)


def test_occlusion_explains_models_without_treeshap():
    rng = np.random.default_rng(0)
    X = rng.random((400, len(FEATURES))).astype(np.float32)
    y = (X[:, 5] > 0.9).astype(int)
    model = FraudModel("random_forest").fit(X, y)
    x = np.full((1, len(FEATURES)), 0.5, np.float32)
    x[0, 5] = 0.99
    assert explain.contributions(model, x, np.full(len(FEATURES), 0.5, np.float32))[0].argmax() == 5


def test_no_model_means_no_scores(processed):
    assert load_current(processed) is None
