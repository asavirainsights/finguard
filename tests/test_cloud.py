"""Cloud readiness that can be checked without an account."""
from pathlib import Path

import pytest
import sqlglot
from sqlglot import exp

from finguard.config import SQL_DIR, load_settings
from finguard.orchestration.runner import Pipeline
from finguard.storage.export import GOLD_TABLES, export_gold
from finguard.storage.lake import lake_for

from conftest import make_settings

SCRIPTS = sorted((SQL_DIR / "snowflake").glob("*.sql"))


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.name)
def test_snowflake_scripts_parse(path: Path):
    assert [s for s in sqlglot.parse(path.read_text(encoding="utf-8"), read="snowflake") if s]


def test_snowflake_tables_have_the_local_columns(trained):
    ddl = sqlglot.parse((SQL_DIR / "snowflake" / "01_setup.sql").read_text(encoding="utf-8"), read="snowflake")
    tables = {s.this.this.name.lower(): [c.name.lower() for c in s.this.expressions if isinstance(c, exp.ColumnDef)]
              for s in ddl if isinstance(s, exp.Create) and s.kind == "TABLE"}
    assert set(tables) == set(GOLD_TABLES)
    with Pipeline(trained[0]).warehouse.connect(read_only=True) as con:
        for table, columns in tables.items():
            assert columns == [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall()], table


def test_snowflake_mart_gives_the_local_result(trained):
    query = sqlglot.parse_one((SQL_DIR / "snowflake" / "03_marts.sql").read_text(encoding="utf-8"), read="snowflake").expression
    with Pipeline(trained[0]).warehouse.connect(read_only=True) as con:
        cloud = con.execute(query.sql(dialect="duckdb") + " ORDER BY 1, 2, 3").fetchall()
        assert cloud == con.execute("SELECT * FROM mart_daily ORDER BY 1, 2, 3").fetchall()


def test_export_writes_every_gold_row(trained, tmp_path):
    counts = export_gold(trained[0], tmp_path)
    with Pipeline(trained[0]).warehouse.connect(read_only=True) as con:
        assert counts == {t: con.execute(f"SELECT count(*) FROM {t}").fetchall()[0][0] for t in GOLD_TABLES}


def test_environment_variables_override_configuration(monkeypatch):
    monkeypatch.setenv("FINGUARD__ENGINE__MEMORY_LIMIT", "2GB")
    monkeypatch.setenv("FINGUARD__STORAGE__ROOT", "abfss://lake@account.dfs.core.windows.net/finguard")
    settings = load_settings()
    assert settings["engine"]["memory_limit"] == "2GB"
    assert settings.table_uri("silver", "transactions") == "abfss://lake@account.dfs.core.windows.net/finguard/lake/silver/transactions"


def test_azure_needs_an_account_name(monkeypatch, tmp_path):
    monkeypatch.delenv("AZURE_STORAGE_ACCOUNT_NAME", raising=False)
    with pytest.raises(RuntimeError):
        lake_for("azure")
    assert lake_for(make_settings(tmp_path)["environment"]).options is None
