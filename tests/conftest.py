"""Shared fixtures. Tests use a small generated bank plus tiny hand-written public-format files,
so they need no downloads and run the same way on a laptop and in CI."""
from __future__ import annotations

import shutil

import pytest

from finguard.config import load_settings
from finguard.orchestration.runner import Pipeline
from finguard.sources.landing import land_bank
from finguard.storage.lake import scan_sql
from finguard.storage.warehouse import scratch

WEEKS = 5

PAYSIM = """record_id,step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,nameDest,oldbalanceDest,newbalanceDest,isFraud,isFlaggedFraud
1,1,PAYMENT,100.50,C1,500.0,399.5,M1,0.0,0.0,0,0
2,1,TRANSFER,181.0,C2,181.0,0.0,C9,0.0,0.0,1,0
3,2,CASH_OUT,181.0,C3,181.0,0.0,C9,181.0,0.0,1,0
4,3,CASH_IN,50.0,C4,0.0,50.0,C9,0.0,0.0,0,0
5,3,DEBIT,20.0,C5,100.0,80.0,C9,0.0,0.0,0,0
"""
BANKSIM = """record_id,step,customer,age,gender,zipcodeOri,merchant,zipMerchant,category,amount,fraud
1,0,'C10','4','M','28007','M20','28007','es_transportation',4.55,0
2,0,'C10','4','M','28007','M20','28007','es_transportation',39.68,0
3,1,'C11','2','F','28007','M21','28007','es_health',900.00,1
"""


def make_settings(root, **overrides):
    values = {
        "storage": {"root": str(root)},
        "engine": {"memory_limit": "600MB", "threads": 2},
        "calendar": {"weeks": WEEKS},
        "synthetic": {"customers": 220, "episodes_per_1000_customers_week": 9.0, "dirty_rate": 0.03, "duplicate_rate": 0.02, "late_rate": 0.03},
        "public": {"paysim_percent": 0, "banksim_percent": 0, "paysim_start": "2025-01-01"},
        "pipeline": {"backoff_seconds": 0.0},
        "ml": {"max_train_rows": 100000},
    }
    for section, extra in overrides.items():
        values.setdefault(section, {}).update(extra)
    return load_settings(**values)


def write_public(settings) -> None:
    folder = sorted(settings.landing_dir.iterdir())[0]
    (folder / "paysim.csv").write_text(PAYSIM)
    (folder / "banksim.csv").write_text(BANKSIM)


@pytest.fixture(scope="session")
def landed(tmp_path_factory):
    """Landing files only. Copy them with `workspace` before processing."""
    settings = make_settings(tmp_path_factory.mktemp("landed"))
    land_bank(settings)
    write_public(settings)
    return settings


@pytest.fixture
def workspace(landed, tmp_path):
    settings = make_settings(tmp_path)
    shutil.copytree(landed.landing_dir, settings.landing_dir)
    return settings


@pytest.fixture(scope="session")
def processed(landed, tmp_path_factory):
    """Fully processed workspace. Treat as read-only."""
    settings = make_settings(tmp_path_factory.mktemp("processed"))
    shutil.copytree(landed.landing_dir, settings.landing_dir)
    Pipeline(settings).run_pending()
    return settings


@pytest.fixture(scope="session")
def trained(processed, tmp_path_factory):
    from finguard.ml.train import train_and_register
    settings = make_settings(tmp_path_factory.mktemp("trained"))
    shutil.copytree(processed.data_dir, settings.data_dir, dirs_exist_ok=True)
    card = train_and_register(settings)
    return settings, card


def lake_query(settings, layer, table, query):
    pipeline = Pipeline(settings)
    con = scratch(settings)
    con.execute(f"CREATE VIEW t AS SELECT * FROM {scan_sql(pipeline.lake.files(settings.table_uri(layer, table)))}")
    return con.execute(query).fetchall()


def fingerprint(settings) -> dict:
    """Order-independent content summary of Silver and Gold, ignoring load timestamps."""
    silver = lake_query(settings, "silver", "transactions",
                        "SELECT count(*), sum(amount), md5(string_agg(transaction_id || amount || event_ts || status, ',' ORDER BY transaction_id)) FROM t")
    pipeline = Pipeline(settings)
    with pipeline.warehouse.connect(read_only=True) as con:
        facts = con.execute("""SELECT count(*), sum(amount), md5(string_agg(concat_ws('|', transaction_key, customer_key, merchant_key, time_key,
            location_key, payment_method_key, amount, batch_id), ',' ORDER BY transaction_key)) FROM fact_transactions""").fetchall()
        dims = [con.execute(f"SELECT count(*), md5(string_agg(d::VARCHAR, ',' ORDER BY d::VARCHAR)) FROM {t} d").fetchall()
                for t in ("dim_customer", "dim_merchant", "dim_payment_method", "dim_location", "dim_time")]
    return {"silver": silver, "facts": facts, "dims": dims}
