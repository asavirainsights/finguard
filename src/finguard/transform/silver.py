"""Silver: typed, standardised, validated and de-duplicated transactions; rejects go to quarantine.

Every Bronze record ends in exactly one place, so bronze = silver + quarantine for each batch.
"""
from __future__ import annotations

from finguard.config import Settings
from finguard.storage.lake import DeltaLakeStorage, scan_sql
from finguard.storage.warehouse import sql

SILVER_COLUMNS = (
    "transaction_id", "source_system", "domain", "customer_id", "merchant_id", "merchant_category", "transaction_type",
    "channel", "amount", "currency", "event_ts", "time_precision", "status", "balance_before", "balance_after",
    "city", "country", "device_id", "device_type", "is_fraud", "customer_age", "customer_gender",
)


def validate(con, settings: Settings, source: str, drop_date: str) -> None:
    """Creates temp tables `canonical` and `validated` from `bronze_batch`. Needs `already_loaded`."""
    mapping = sql(f"silver_{source}").replace("{paysim_start}", settings["public"]["paysim_start"]) \
        .replace("{calendar_start}", settings["calendar"]["start"])
    con.execute(f"CREATE OR REPLACE TEMP TABLE canonical AS {mapping}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE validated AS {sql('silver_validate').replace('{drop_date}', drop_date)}")


def load_known_ids(con, lake: DeltaLakeStorage, settings: Settings, source: str, batch_id: str) -> None:
    files = lake.files(settings.table_uri("silver", "transactions"))
    con.execute("CREATE OR REPLACE TEMP TABLE already_loaded(transaction_id VARCHAR)")
    if files:
        con.execute(f"""INSERT INTO already_loaded SELECT transaction_id FROM {scan_sql(files)}
                        WHERE source_system = '{source}' AND _batch_id <> '{batch_id}'""")


def write_silver(con, lake: DeltaLakeStorage, settings: Settings, source: str, batch_id: str, drop_date: str) -> tuple[int, int]:
    cols = ", ".join(SILVER_COLUMNS)
    good = con.sql(f"""SELECT {cols}, DATE '{drop_date}' AS drop_date, _batch_id, _record_hash
                           FROM validated WHERE rejection_reason IS NULL ORDER BY event_ts, transaction_id""").to_arrow_table()
    bad = con.sql(f"""SELECT _batch_id, '{source}' AS source_system, DATE '{drop_date}' AS drop_date, transaction_id,
                                 rejection_reason, to_json(b) AS raw_record
                          FROM validated v JOIN bronze_batch b USING (_batch_id, _row_number)
                          WHERE rejection_reason IS NOT NULL ORDER BY _row_number""").to_arrow_table()
    # Quarantine first: if the process dies between the writes, the batch is simply replayed.
    lake.replace_batch(settings.table_uri("silver", "quarantine"), bad, batch_id)
    lake.replace_batch(settings.table_uri("silver", "transactions"), good, batch_id)
    return good.num_rows, bad.num_rows
