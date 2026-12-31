"""Warehouse interface with the local DuckDB implementation."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

import duckdb

from finguard.config import SQL_DIR, Settings


class Warehouse(Protocol):
    def connect(self, read_only: bool = False): ...


class DuckDBWarehouse:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path: Path = settings.warehouse_path

    def connect(self, read_only: bool = False) -> duckdb.DuckDBPyConnection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(self.path), read_only=read_only)
        tune(con, self.settings)
        if not read_only:
            con.execute((SQL_DIR / "warehouse_schema.sql").read_text(encoding="utf-8"))
        return con


def tune(con: duckdb.DuckDBPyConnection, settings: Settings) -> None:
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    con.execute(f"SET memory_limit='{settings['engine']['memory_limit']}'")
    con.execute(f"SET threads={int(settings['engine']['threads'])}")
    con.execute(f"SET temp_directory='{settings.tmp_dir.as_posix()}'")
    con.execute("SET TimeZone='UTC'")


def scratch(settings: Settings) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    tune(con, settings)
    return con


def sql(name: str) -> str:
    return (SQL_DIR / "transform" / f"{name}.sql").read_text(encoding="utf-8")
