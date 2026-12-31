"""Gold: star schema and features, loaded incrementally or rebuilt from Silver.

Incremental rule: for each domain, find the earliest event time among the new batches, delete
everything from that moment on, and recompute it from Silver history. For on-time data that is
just the new rows; for late data it is everything the late rows can influence. The result is
therefore the same as a full rebuild (tested, and measured in experiment E3).
"""
from __future__ import annotations

from finguard.config import Settings
from finguard.sources.reference import CITIES
from finguard.storage.lake import DeltaLakeStorage, scan_sql
from finguard.storage.warehouse import sql

HISTORY_COLUMNS = ("transaction_id, source_system, domain, customer_id, merchant_id, merchant_category, transaction_type, channel, "
                   "amount, currency, event_ts, time_precision, status, balance_before, balance_after, city, device_id, device_type, "
                   "is_fraud, customer_age, customer_gender, drop_date, _batch_id")


def load_static_dimensions(con, settings: Settings) -> None:
    if not con.execute("SELECT count(*) FROM dim_location").fetchall()[0][0]:
        con.register("cities_df", CITIES)
        con.execute("""INSERT INTO dim_location SELECT skey(city), city, country, latitude, longitude FROM cities_df
                       UNION ALL SELECT 0, 'Unknown', NULL, NULL, NULL""")
        con.unregister("cities_df")
    if not con.execute("SELECT count(*) FROM dim_time").fetchall()[0][0]:
        start, days = settings["calendar"]["start"], settings["calendar"]["weeks"] * settings["calendar"]["drop_days"] + 60
        con.execute(f"""INSERT INTO dim_time SELECT strftime(t, '%Y%m%d%H')::INTEGER, t::DATE, hour(t), dayofweek(t), dayname(t),
            date_trunc('week', t)::DATE, date_trunc('month', t)::DATE, dayofweek(t) IN (0, 6), hour(t) < 6
            FROM range(TIMESTAMP '{start}', TIMESTAMP '{start}' + to_days({days}), INTERVAL 1 HOUR) r(t)""")


def refresh(con, lake: DeltaLakeStorage, settings: Settings, batch_ids: list[str] | None, on_step=lambda name: None) -> dict[str, int]:
    """Bring Gold up to date. batch_ids=None rebuilds everything. Runs in one transaction."""
    files = lake.files(settings.table_uri("silver", "transactions"))
    customers = lake.files(settings.table_uri("bronze", "customers"))
    if not files:
        return {"rows": 0}
    con.execute(f"CREATE OR REPLACE TEMP VIEW history AS SELECT {HISTORY_COLUMNS} FROM {scan_sql(files)}")
    con.execute("BEGIN")
    try:
        load_static_dimensions(con, settings)
        if batch_ids is None:
            where, new_customers = "", bool(customers)
        else:
            listing = ", ".join(f"'{b}'" for b in batch_ids) or "''"
            where, new_customers = f"WHERE _batch_id IN ({listing})", any(b.startswith("customers") for b in batch_ids)
        con.execute(f"CREATE OR REPLACE TEMP TABLE changed AS SELECT domain, min(event_ts) AS from_ts FROM history {where} GROUP BY domain")
        if batch_ids is None:
            con.execute("UPDATE changed SET from_ts = TIMESTAMP '1900-01-01'")
            for table in ("dim_customer", "dim_merchant", "dim_payment_method"):
                con.execute(f"DELETE FROM {table}")
        if new_customers:
            con.execute(f"CREATE OR REPLACE TEMP VIEW bronze_customers AS SELECT * FROM {scan_sql(customers)}")
            con.execute(sql("gold_customers_scd2"))
        for table in ("fact_transactions", "transaction_features"):
            con.execute(f"DELETE FROM {table} USING changed c WHERE {table}.domain = c.domain AND {table}.event_ts >= c.from_ts")
        con.execute("""CREATE OR REPLACE TEMP TABLE target AS SELECT h.* FROM history h JOIN changed c
                       ON h.domain = c.domain AND h.event_ts >= c.from_ts""")
        on_step("gold.mid_transaction")
        con.execute(sql("gold_dimensions"))
        con.execute(sql("gold_facts"))
        con.execute(sql("gold_features"))
        rows = con.execute("SELECT count(*) FROM target").fetchall()[0][0]
        con.execute("DELETE FROM transaction_scores WHERE transaction_key IN (SELECT skey(transaction_id) FROM target)")
        con.execute("DELETE FROM fact_fraud_alerts WHERE transaction_key IN (SELECT skey(transaction_id) FROM target)")
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    finally:
        for table in ("target", "seen_customer", "merged_customer", "merged_merchant"):
            con.execute(f"DROP TABLE IF EXISTS temp.{table}")
    return {"rows": rows}
