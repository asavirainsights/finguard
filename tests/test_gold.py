import shutil

import pytest

from finguard.ml.data import FEATURES
from finguard.orchestration.runner import Pipeline
from finguard.transform import gold

from conftest import fingerprint, make_settings


@pytest.fixture(scope="module")
def con(processed):
    c = Pipeline(processed).warehouse.connect(read_only=True)
    yield c
    c.close()


def one(con, q):
    return con.execute(q).fetchall()[0][0]


@pytest.mark.parametrize("dim,key", [("dim_customer", "customer_key"), ("dim_merchant", "merchant_key"), ("dim_time", "time_key"),
                                     ("dim_location", "location_key"), ("dim_payment_method", "payment_method_key")])
def test_star_schema_integrity(con, dim, key):
    assert one(con, f"SELECT count(*) - count(DISTINCT {key}) FROM {dim}") == 0
    assert one(con, f"SELECT count(*) FROM fact_transactions f ANTI JOIN {dim} d USING ({key})") == 0


def test_facts_match_silver_after_every_run(processed):
    rows = Pipeline(processed).ops.query("SELECT check_name, passed FROM reconciliation")
    assert len(rows) == 5 * 7 and all(r["passed"] for r in rows)


def test_incremental_load_equals_full_rebuild(processed, tmp_path):
    """The central guarantee of the Gold layer, with late and duplicate records present."""
    copy = make_settings(tmp_path)
    shutil.copytree(processed.data_dir, copy.data_dir, dirs_exist_ok=True)
    pipeline = Pipeline(copy)
    con = pipeline.warehouse.connect()
    con.execute("CREATE TABLE before_f AS SELECT * FROM transaction_features")
    incremental = fingerprint_after_close(con, copy)
    con = pipeline.warehouse.connect()
    gold.refresh(con, pipeline.lake, copy, None)
    checks = " OR ".join(f"(a.{f} IS NULL) <> (b.{f} IS NULL) OR abs(a.{f} - b.{f}) > 1e-3 * greatest(1, abs(a.{f}))" for f in FEATURES)
    assert one(con, f"SELECT count(*) FROM before_f a JOIN transaction_features b USING (transaction_key) WHERE {checks}") == 0
    assert one(con, "SELECT count(*) FROM before_f") == one(con, "SELECT count(*) FROM transaction_features")
    assert fingerprint_after_close(con, copy) == incremental


def fingerprint_after_close(con, settings):
    con.close()
    return fingerprint(settings)


def test_customer_history_is_type_2(con):
    moved = one(con, "SELECT count(*) FROM (SELECT customer_id FROM dim_customer WHERE domain='finbank' GROUP BY 1 HAVING count(*)=2)")
    assert moved > 0
    assert one(con, """SELECT count(*) FROM dim_customer a JOIN dim_customer b USING (domain, customer_id)
                       WHERE a.valid_from < b.valid_from AND a.valid_to > b.valid_from""") == 0
    assert one(con, """SELECT count(*) FROM fact_transactions f JOIN dim_customer c USING (customer_key)
                       WHERE f.event_ts < c.valid_from OR f.event_ts >= c.valid_to""") == 0


def test_features_match_an_independent_calculation(con):
    """Recompute velocity, declines and mean ratio in plain Python for real customers."""
    rows = con.execute("""SELECT c.customer_id, epoch(f.event_ts), f.amount::DOUBLE, f.status, x.cust_tx_1h, x.cust_tx_24h, x.cust_declined_24h,
        x.amount_to_cust_mean, x.cust_tx_count FROM fact_transactions f JOIN transaction_features x USING (transaction_key)
        JOIN dim_customer c USING (customer_key) WHERE f.domain='finbank' AND c.customer_id < 'C000040'""").fetchall()
    assert len(rows) > 500
    by_customer: dict = {}
    for r in rows:
        by_customer.setdefault(r[0], []).append(r)
    for customer in by_customer.values():
        for _, t, amount, _, h1, h24, declined, ratio, count in customer:
            past = [r for r in customer if r[1] < t]
            assert h1 == sum(r[1] >= t - 3600 for r in past)
            assert h24 == sum(r[1] >= t - 86400 for r in past)
            assert declined == sum(r[1] >= t - 86400 and r[3] == "DECLINED" for r in past)
            assert count == len(past)
            if past:
                assert ratio == pytest.approx(min(1000, amount / (sum(r[2] for r in past) / len(past))), rel=1e-3)


def test_features_never_look_ahead(processed, tmp_path):
    """Features of early rows must be identical when later drops do not exist yet."""
    early = make_settings(tmp_path)
    shutil.copytree(processed.landing_dir, early.landing_dir)
    Pipeline(early).run_pending(2)
    cols = ", ".join(f"round({f}, 2)" for f in FEATURES)
    # Rows older than the late-arrival window cannot be changed by late records either.
    q = f"SELECT transaction_key, {cols} FROM transaction_features WHERE event_ts < TIMESTAMP '2025-01-08' - INTERVAL 5 DAY ORDER BY 1"
    with Pipeline(early).warehouse.connect(read_only=True) as a, Pipeline(processed).warehouse.connect(read_only=True) as b:
        left, right = a.execute(q).fetchall(), b.execute(q).fetchall()
    assert len(left) > 100 and left == right


def test_marts_add_up(con):
    total = one(con, "SELECT count(*) FROM fact_transactions")
    assert one(con, "SELECT sum(transactions) FROM mart_daily") == total
    for dim in ("transaction_type", "channel", "merchant_category", "location"):
        assert one(con, f"SELECT sum(transactions) FROM mart_breakdown WHERE dimension='{dim}'") == total


def test_haversine(con):
    assert one(con, "SELECT haversine_km(51.51, -0.13, 48.86, 2.35)") == pytest.approx(343, abs=5)
