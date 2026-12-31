"""Bronze: raw records exactly as delivered (all text), plus lineage columns."""
from __future__ import annotations

import hashlib
from pathlib import Path

import duckdb
import pyarrow as pa

from finguard.config import Settings
from finguard.storage.lake import DeltaLakeStorage, scan_sql

SOURCES = ("core_banking", "card_gateway", "paysim", "banksim", "customers")
TRANSACTION_SOURCES = SOURCES[:4]
LINEAGE = ("_batch_id", "_source", "_source_file", "_row_number", "_record_hash", "_ingested_at")

# Columns the Silver mapping cannot work without. Extra columns are accepted and reported.
REQUIRED = {
    "core_banking": ["txn_ref", "cust_no", "txn_type", "amt", "txn_time", "counterparty", "status"],
    "card_gateway": ["id", "customer", "type", "amount", "ts_ms", "merchant", "response"],
    "paysim": ["record_id", "step", "type", "amount", "nameOrig", "oldbalanceOrg", "nameDest", "isFraud"],
    "banksim": ["record_id", "step", "customer", "merchant", "category", "amount", "fraud"],
    "customers": ["customer_id", "segment", "age_band", "home_city", "snapshot_date"],
}


class MissingColumnsError(ValueError):
    """The file cannot be interpreted; the whole file is rejected, not retried."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _relation(con: duckdb.DuckDBPyConnection, path: Path) -> tuple[str, list[str]]:
    p = path.as_posix().replace("'", "''")
    if path.suffix == ".jsonl":
        base = f"read_json('{p}', format='newline_delimited', sample_size=-1)"
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {base}").fetchall()]
        spec = ", ".join(f"'{c}': 'VARCHAR'" for c in cols)
        return f"read_json('{p}', format='newline_delimited', columns={{{spec}}})", cols
    rel = f"read_csv('{p}', all_varchar=true, header=true, delim=',', quote='\"', null_padding=true, parallel=false)"
    return rel, [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {rel}").fetchall()]


def read_raw(con: duckdb.DuckDBPyConnection, path: Path, source: str, batch_id: str, ingested_at: str) -> pa.Table:
    rel, cols = _relation(con, path)
    missing = [c for c in REQUIRED[source] if c not in cols]
    if missing:
        raise MissingColumnsError(f"{path.name}: missing required columns {missing}")
    hashed = ", ".join(f"coalesce(\"{c}\", '')" for c in cols)
    quoted = ", ".join(f'"{c}"' for c in cols)
    return con.sql(
        f"""SELECT {quoted}, ?::VARCHAR AS _batch_id, ?::VARCHAR AS _source, ?::VARCHAR AS _source_file,
                   row_number() OVER () AS _row_number, md5(concat_ws('|', {hashed})) AS _record_hash,
                   ?::VARCHAR AS _ingested_at FROM {rel}""",
        params=[batch_id, source, path.name, ingested_at],
    ).to_arrow_table()


def ingest(con, lake: DeltaLakeStorage, settings: Settings, path: Path, source: str, batch_id: str, ingested_at: str) -> int:
    table = read_raw(con, path, source, batch_id, ingested_at)
    lake.replace_batch(settings.table_uri("bronze", source), table, batch_id)
    return table.num_rows


def batch_view(con, lake: DeltaLakeStorage, settings: Settings, source: str, batch_id: str, name: str = "bronze_batch") -> None:
    files = lake.files(settings.table_uri("bronze", source))
    con.execute(f"CREATE OR REPLACE TEMP TABLE {name} AS SELECT * FROM {scan_sql(files)} WHERE _batch_id = '{batch_id}'")
