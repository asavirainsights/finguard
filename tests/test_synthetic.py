import numpy as np
import pytest

from finguard.sources.synthetic import SCENARIOS, BankConfig, generate


@pytest.fixture(scope="module")
def bank():
    return generate(BankConfig(customers=600, weeks=12, episodes_per_1000_customers_week=5))


def test_same_seed_gives_the_same_bank(bank):
    again = generate(BankConfig(customers=600, weeks=12, episodes_per_1000_customers_week=5))
    assert bank.transactions.equals(again.transactions)


def test_all_scenarios_occur_and_fraud_is_rare(bank):
    df = bank.transactions
    assert set(df["scenario"].dropna()) == set(SCENARIOS)
    assert 0 < df["is_fraud"].mean() < 0.05
    assert (df["scenario"].notna() == df["is_fraud"]).all()


def test_balances_are_consistent_and_never_negative(bank):
    df = bank.transactions
    signed = np.where(df["status"] != "APPROVED", 0, np.where(df["transaction_type"] == "DEPOSIT", df["amount"], -df["amount"]))
    assert np.allclose(df["balance_before"] + signed, df["balance_after"], atol=0.011)
    assert df["balance_after"].min() >= -0.01


def test_activity_does_not_change_at_the_end_of_the_period(bank):
    """Regression: salaries and fraud once stopped before the last week, which distorted the live drop."""
    df = bank.transactions
    week = (df["event_ts"] - df["event_ts"].min()).dt.days // 7
    for selected in (df["transaction_type"] == "DEPOSIT", df["is_fraud"]):
        per_week = week[selected].value_counts().reindex(range(12), fill_value=0)
        assert per_week[11] > 0.4 * per_week[4:11].mean()
