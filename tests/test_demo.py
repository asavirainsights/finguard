"""The committed sample must be enough to run the whole platform."""
from finguard.demo import SAMPLE, run_demo


def test_sample_holds_generated_data_only():
    names = {f.name for f in SAMPLE.rglob("*.*")}
    assert {"core_banking.csv", "card_gateway.jsonl", "customers.csv"} <= names
    assert not names & {"paysim.csv", "banksim.csv"}


def test_demo_runs_end_to_end_and_is_repeatable(tmp_path):
    first = run_demo(tmp_path / "demo")
    assert first["transactions"] > 8000 and first["alerts"] > 0
    assert run_demo(tmp_path / "demo") == first
