"""Writes the Gold tables as Parquet, the hand-over format for a cloud warehouse stage."""
from __future__ import annotations

from pathlib import Path

from finguard.config import Settings
from finguard.storage.warehouse import DuckDBWarehouse

GOLD_TABLES = ("dim_customer", "dim_merchant", "dim_time", "dim_location", "dim_payment_method",
               "fact_transactions", "transaction_scores", "fact_fraud_alerts", "fact_customer_risk")


def export_gold(settings: Settings, target: str | Path | None = None) -> dict[str, int]:
    root, counts = Path(target or settings.data_dir / "export"), {}
    with DuckDBWarehouse(settings).connect(read_only=True) as con:
        for table in GOLD_TABLES:
            folder = root / table
            folder.mkdir(parents=True, exist_ok=True)
            path = (folder / "part-0.parquet").as_posix().replace("'", "''")
            con.execute(f"COPY (SELECT * FROM {table}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)").fetchall()
            counts[table] = con.execute(f"SELECT count(*) FROM read_parquet('{path}')").fetchall()[0][0]
    return counts
