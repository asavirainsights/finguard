import json

import pandas as pd
import pytest

from finguard.ingestion import bronze
from finguard.orchestration.runner import Pipeline
from finguard.storage.warehouse import scratch

from conftest import lake_query


def test_every_landed_record_reaches_bronze(processed):
    rows = Pipeline(processed).ops.query("SELECT * FROM files")
    assert len(rows) >= 12
    assert all(r["rows_landed"] == r["rows_bronze"] for r in rows)
    for source in bronze.SOURCES:
        in_table = lake_query(processed, "bronze", source, "SELECT count(*) FROM t")[0][0]
        assert in_table == sum(r["rows_bronze"] for r in rows if r["source"] == source)


def test_bronze_keeps_original_text_and_lineage(processed):
    first = sorted(processed.landing_dir.iterdir())[0]
    raw = pd.read_csv(first / "core_banking.csv", dtype=str, keep_default_na=False)
    got = lake_query(processed, "bronze", "core_banking",
                     f"SELECT txn_ref, amt, txn_time, _source_file, _ingested_at FROM t WHERE _batch_id='core_banking@{first.name}' ORDER BY _row_number")
    assert [g[0] for g in got] == raw["txn_ref"].tolist()
    assert [g[1] or "" for g in got] == raw["amt"].tolist()      # "N/A", "-12.00" and "1,234.50" are untouched
    assert all(g[3] == "core_banking.csv" and g[4] for g in got)


def test_schema_change_adds_column_without_breaking_old_batches(processed):
    values = dict(lake_query(processed, "bronze", "card_gateway", "SELECT wallet_provider IS NULL, count(*) FROM t GROUP BY 1"))
    assert values[True] > 0 and values[False] > 0
    detail = Pipeline(processed).ops.query("SELECT detail FROM quality_results WHERE check_name='schema' AND pass_rate<1 AND layer='bronze'")
    assert len(detail) == 1 and "wallet_provider" in detail[0]["detail"]


def test_missing_required_column_rejects_only_that_file(workspace):
    first = sorted(workspace.landing_dir.iterdir())[0]
    pd.read_csv(first / "core_banking.csv", dtype=str).drop(columns=["amt"]).to_csv(first / "core_banking.csv", index=False)
    pipeline = Pipeline(workspace)
    pipeline.run_pending(1)
    states = {r["source"]: r["state"] for r in pipeline.ops.query("SELECT source, state FROM files")}
    assert states["core_banking"] == "REJECTED" and states["card_gateway"] == "GOLD"
    assert pipeline.ops.query("SELECT * FROM quality_alerts WHERE check_name='schema'")


def test_same_file_delivered_again_is_ignored(workspace):
    pipeline = Pipeline(workspace)
    pipeline.run_pending(1)
    before = lake_query(workspace, "silver", "transactions", "SELECT count(*) FROM t")
    first = sorted(workspace.landing_dir.iterdir())[0]
    (first / "card_gateway__resend.jsonl").write_bytes((first / "card_gateway.jsonl").read_bytes())
    pipeline.run_drop(first.name)
    assert pipeline.ops.file(f"card_gateway__resend@{first.name}")["state"] == "DUPLICATE_FILE"
    assert lake_query(workspace, "silver", "transactions", "SELECT count(*) FROM t") == before


def test_json_reader_keeps_numbers_as_text(workspace, tmp_path):
    path = tmp_path / "card_gateway.jsonl"
    row = {"id": "1", "customer": "C1", "type": "PURCHASE", "amount": "012.50", "ts_ms": "1", "merchant": "M", "response": "00"}
    path.write_text(json.dumps(row) + "\n")
    table = bronze.read_raw(scratch(workspace), path, "card_gateway", "b", "now")
    assert table["amount"][0].as_py() == "012.50"


def test_required_columns_error(workspace, tmp_path):
    path = tmp_path / "paysim.csv"
    path.write_text("a,b\n1,2\n")
    with pytest.raises(bronze.MissingColumnsError):
        bronze.read_raw(scratch(workspace), path, "paysim", "b", "now")
