import pandas as pd
import pytest

from finguard.orchestration.runner import Pipeline
from finguard.quality.checks import psi
from finguard.sources.landing import DIRT_REJECT, DIRT_REPAIR

from conftest import lake_query


@pytest.fixture(scope="module")
def truth(landed):
    return pd.read_parquet(landed.data_dir / "ground_truth" / "synthetic_truth.parquet")


def test_bronze_equals_silver_plus_quarantine(processed):
    for r in Pipeline(processed).ops.query("SELECT * FROM files WHERE source<>'customers'"):
        assert r["rows_bronze"] == r["rows_silver"] + r["rows_quarantined"], r["batch_id"]


def test_injected_errors_are_quarantined_with_the_right_reason(processed, truth):
    got = pd.DataFrame(lake_query(processed, "silver", "quarantine", "SELECT transaction_id, rejection_reason FROM t"), columns=["id", "reason"])
    expected = {"missing_amount": "MISSING_AMOUNT", "text_amount": "INVALID_AMOUNT", "negative_amount": "NEGATIVE_AMOUNT",
                "bad_timestamp": "INVALID_TIMESTAMP", "future_timestamp": "FUTURE_TIMESTAMP", "missing_customer": "MISSING_CUSTOMER",
                "unknown_type": "UNKNOWN_TYPE"}
    assert set(expected) == set(DIRT_REJECT)
    for dirt, reason in expected.items():
        ids = set(truth.loc[truth["dirt"] == dirt, "transaction_id"])
        assert ids and ids <= set(got.loc[got["reason"] == reason, "id"]), dirt


def test_no_valid_record_is_quarantined(processed, truth):
    bad = {r[0] for r in lake_query(processed, "silver", "quarantine", "SELECT transaction_id FROM t WHERE rejection_reason NOT LIKE 'DUPLICATE%'")}
    clean = set(truth.loc[truth["dirt"].isna() | truth["dirt"].isin(DIRT_REPAIR), "transaction_id"])
    assert not bad & clean


def test_repairable_values_are_standardised(processed, landed, truth):
    from finguard.sources.landing import bank_config
    from finguard.sources.synthetic import generate
    original = generate(bank_config(landed)).transactions.set_index("transaction_id")
    ids = truth.loc[truth["dirt"].isin(DIRT_REPAIR), "transaction_id"].unique()
    rows = lake_query(processed, "silver", "transactions", "SELECT transaction_id, transaction_type, amount::DOUBLE, city FROM t WHERE source_system IN ('core_banking','card_gateway')")
    silver = {r[0]: r[1:] for r in rows}
    assert len(ids) > 20
    for i in ids:
        assert silver[i] == (original.at[i, "transaction_type"], original.at[i, "amount"], original.at[i, "city"])


def test_duplicates_removed_within_and_across_batches(processed):
    assert lake_query(processed, "silver", "transactions", "SELECT count(*) - count(DISTINCT transaction_id) FROM t") == [(0,)]
    reasons = {r[0] for r in lake_query(processed, "silver", "quarantine", "SELECT DISTINCT rejection_reason FROM t")}
    assert {"DUPLICATE_IN_BATCH", "DUPLICATE_OF_EARLIER_BATCH"} <= reasons


def test_public_formats_map_to_the_common_schema(processed):
    rows = lake_query(processed, "silver", "transactions", """SELECT transaction_id, transaction_type, customer_id, merchant_category, event_ts::VARCHAR, is_fraud
        FROM t WHERE source_system IN ('paysim','banksim') ORDER BY 1""")
    assert rows[0] == ("BS000000001", "PURCHASE", "BS-C10", "transportation", "2025-01-01 00:00:00", False)
    assert rows[2][5] is True
    assert [r[1] for r in rows[3:]] == ["PURCHASE", "TRANSFER", "WITHDRAWAL", "DEPOSIT", "BILL_PAYMENT"]
    assert rows[5][4] == "2025-01-01 01:00:00"      # PaySim step 2 is the second hour


def test_quality_score_improves_from_bronze_to_silver(processed):
    rows = Pipeline(processed).ops.query("""SELECT b.score b, s.score s FROM quality_scores b JOIN quality_scores s USING(batch_id)
        WHERE b.layer='bronze' AND s.layer='silver' AND b.source IN ('core_banking','card_gateway')""")
    assert rows and all(0 <= r["b"] < r["s"] <= 100 for r in rows)


def test_quality_alert_fires_below_threshold(workspace):
    workspace.values["quality"]["thresholds"]["validity"] = 0.9999
    pipeline = Pipeline(workspace)
    pipeline.run_pending(1)
    alert = pipeline.ops.query("SELECT * FROM quality_alerts WHERE check_name='validity'")
    assert alert and alert[0]["observed"] < alert[0]["threshold"]


def test_late_records_are_measured(processed):
    rates = [r["pass_rate"] for r in Pipeline(processed).ops.query(
        "SELECT pass_rate FROM quality_results WHERE check_name='timeliness' AND layer='bronze' AND source='card_gateway' ORDER BY drop_date")]
    assert rates[0] == 1.0 and min(rates[1:]) < 1.0


def test_psi_properties():
    assert psi([10, 20, 30], [100, 200, 300]) == pytest.approx(0)
    assert psi([90, 10], [10, 90]) > 0.25
