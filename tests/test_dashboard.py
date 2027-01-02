"""Every page must render from real pipeline output without an exception."""
import os
import shutil

import pytest
from streamlit.testing.v1 import AppTest

from finguard.config import PROJECT_ROOT
from finguard.performance.optimize import optimize_lake

from conftest import make_settings

APP = str(PROJECT_ROOT / "dashboard" / "app.py")
PAGES = ("overview", "fraud", "transactions", "models", "engineering", "performance")


@pytest.fixture(scope="module")
def app(trained, tmp_path_factory):
    settings = make_settings(tmp_path_factory.mktemp("dashboard"))
    shutil.copytree(trained[0].data_dir, settings.data_dir, dirs_exist_ok=True)
    optimize_lake(settings)
    os.environ["FINGUARD__STORAGE__ROOT"] = str(settings.data_dir)
    yield lambda page: AppTest.from_file(APP, default_timeout=60).run().switch_page(f"views/{page}.py").run()
    del os.environ["FINGUARD__STORAGE__ROOT"]


def text(page) -> str:
    return " ".join(m.value for m in page.markdown)


@pytest.mark.parametrize("name", PAGES)
def test_page_renders(app, name):
    page = app(name)
    assert not page.exception, page.exception
    assert "fg-title" in text(page)


def test_search_finds_one_transaction(app, trained):
    from finguard.orchestration.runner import Pipeline
    with Pipeline(trained[0]).warehouse.connect(read_only=True) as con:
        wanted = con.execute("SELECT transaction_id FROM fact_fraud_alerts JOIN fact_transactions USING (transaction_key) ORDER BY 1 LIMIT 1").fetchall()[0][0]
    page = app("transactions")
    page.text_input[0].set_value(wanted).run()
    assert not page.exception
    assert "1 matching transactions" in text(page)
    assert page.subheader[0].value == f"Transaction {wanted}"


def test_search_input_is_a_parameter_not_sql(app):
    page = app("transactions")
    page.text_input[0].set_value("' OR 1=1 --").run()
    assert not page.exception
    assert "0 matching transactions" in text(page)


def test_overview_separates_labels_from_predictions(app):
    body = text(app("overview"))
    assert "Labels from the simulators, not predictions" in body and "Scored High risk by the model" in body


def test_performance_page_survives_a_failing_lake_reader(app, monkeypatch):
    import subprocess

    import streamlit as st

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(0xC0000005, "inventory")
    st.cache_data.clear()
    monkeypatch.setattr(subprocess, "run", fail)
    page = app("performance")
    assert not page.exception
    assert any("could not be read" in c.value for c in page.caption)
    st.cache_data.clear()


def test_overview_period_changes_the_totals(app):
    page = app("overview")
    everything = text(page)
    page.segmented_control[0].set_value("30 days").run()
    assert not page.exception
    assert text(page) != everything


def test_views_have_no_expressions_that_streamlit_would_print():
    """Streamlit 'magic' prints the value of bare expressions such as `a() if x else b()`, which once put its own help text on a page."""
    import ast
    from pathlib import Path

    for path in (Path(__file__).parents[1] / "dashboard").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Expr):
                assert isinstance(node.value, (ast.Call, ast.Constant)), f"{path.name}:{node.lineno}"
