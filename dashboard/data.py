"""Read-only data access. Connections are opened per query and closed, so the pipeline can write in between."""
from __future__ import annotations

import json

import duckdb
import pandas as pd
import streamlit as st

from finguard.config import PROJECT_ROOT, load_settings
from finguard.orchestration.ops import OpsStore
from finguard.storage.warehouse import DuckDBWarehouse

SETTINGS = load_settings()
SOURCES = {"card_gateway": "Card gateway", "core_banking": "Core banking", "paysim": "PaySim", "banksim": "BankSim"}
EVALUATED = ("test", "live")     # periods the model never saw


def _version(path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@st.cache_data(show_spinner=False, max_entries=200)
def _warehouse(query: str, params: tuple, version: float) -> pd.DataFrame:
    with DuckDBWarehouse(SETTINGS).connect(read_only=True) as con:
        return con.execute(query, list(params)).df()


def warehouse(query: str, params: tuple = ()) -> pd.DataFrame:
    if not SETTINGS.warehouse_path.exists():
        st.warning("No warehouse found. Run `python -m finguard land` and `python -m finguard run` first.")
        st.stop()
    try:
        return _warehouse(query, params, _version(SETTINGS.warehouse_path))
    except (duckdb.IOException, duckdb.ConnectionException):
        st.info("The pipeline is writing to the warehouse. Reload this page in a moment.")
        st.stop()


def ops(query: str) -> pd.DataFrame:
    store = OpsStore(SETTINGS.ops_path)
    try:
        return pd.read_sql_query(query, store.con)
    finally:
        store.close()


def model_card() -> dict | None:
    pointer = SETTINGS.models_dir / "current.json"
    if not pointer.exists():
        return None
    return json.loads((SETTINGS.models_dir / json.loads(pointer.read_text())["card"]).read_text())


def optimization() -> dict | None:
    path = SETTINGS.data_dir / "performance" / "optimization.json"
    return json.loads(path.read_text()) if path.exists() else None


def experiment(name: str) -> dict | None:
    path = PROJECT_ROOT / "results" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
