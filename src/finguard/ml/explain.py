"""Per-alert reasons.

Tree boosting models use exact TreeSHAP contributions from XGBoost. Other models fall back to
occlusion: replace one feature by its typical value and record how much the score drops.
A reason describes what moved the model's score. It is not proof of fraud or of a cause.
"""
from __future__ import annotations

import numpy as np

from finguard.ml.data import FEATURES

INDEX = {name: i for i, name in enumerate(FEATURES)}


def _v(row: np.ndarray, name: str) -> float:
    return float(row[INDEX[name]])


REASONS = {
    "amount": lambda r: f"Amount of {_v(r, 'amount'):,.0f}",
    "log_amount": lambda r: f"Amount of {_v(r, 'amount'):,.0f}",
    "is_round_amount": lambda r: "Round amount" if _v(r, "is_round_amount") else "Non-round amount",
    "amount_to_balance": lambda r: f"Uses {min(_v(r, 'amount_to_balance'), 9.99):.0%} of the available balance" if _v(r, "amount_to_balance") <= 1.0001 else "Amount exceeds the recorded balance",
    "balance_before": lambda r: f"Account balance of {_v(r, 'balance_before'):,.0f} before the transaction",
    "hour": lambda r: f"Hour of day ({_v(r, 'hour'):.0f}:00)",
    "day_of_week": lambda r: "Day of the week",
    "is_night": lambda r: "Night-time transaction" if _v(r, "is_night") else "Time of day",
    "is_transfer": lambda r: "Money transfer" if _v(r, "is_transfer") else "Transaction type",
    "is_withdrawal": lambda r: "Cash withdrawal" if _v(r, "is_withdrawal") else "Transaction type",
    "is_online": lambda r: "Online payment" if _v(r, "is_online") else "Payment channel",
    "is_mobile_app": lambda r: "Mobile app payment" if _v(r, "is_mobile_app") else "Payment channel",
    "is_declined": lambda r: "Transaction was declined" if _v(r, "is_declined") else "Transaction was approved",
    "cust_tx_count": lambda r: f"Customer history of {_v(r, 'cust_tx_count'):.0f} transactions",
    "cust_tx_1h": lambda r: f"{_v(r, 'cust_tx_1h'):.0f} transactions in the previous hour",
    "cust_tx_24h": lambda r: f"{_v(r, 'cust_tx_24h'):.0f} transactions in the previous 24 hours",
    "cust_tx_7d": lambda r: f"{_v(r, 'cust_tx_7d'):.0f} transactions in the previous 7 days",
    "cust_amount_24h": lambda r: f"{_v(r, 'cust_amount_24h'):,.0f} spent in the previous 24 hours",
    "cust_amount_7d": lambda r: f"{_v(r, 'cust_amount_7d'):,.0f} spent in the previous 7 days",
    "cust_declined_1h": lambda r: f"{_v(r, 'cust_declined_1h'):.0f} declined attempts in the previous hour",
    "cust_declined_24h": lambda r: f"{_v(r, 'cust_declined_24h'):.0f} declined attempts in the previous 24 hours",
    "amount_to_cust_mean": lambda r: f"{_v(r, 'amount_to_cust_mean'):.1f}x the customer's average amount",
    "amount_zscore": lambda r: f"Amount is {_v(r, 'amount_zscore'):+.1f} standard deviations from the customer's norm",
    "hours_since_last": lambda r: f"{_v(r, 'hours_since_last') * 60:.0f} minutes since the previous transaction" if _v(r, "hours_since_last") < 2 else f"{_v(r, 'hours_since_last'):.0f} hours since the previous transaction",
    "is_new_device": lambda r: "Device never used by this customer" if _v(r, "is_new_device") else "Known device",
    "is_new_merchant": lambda r: "First payment to this merchant or payee" if _v(r, "is_new_merchant") else "Known merchant",
    "is_new_category": lambda r: "First purchase in this category" if _v(r, "is_new_category") else "Known category",
    "is_new_city": lambda r: "City never used by this customer" if _v(r, "is_new_city") else "Known city",
    "km_from_home": lambda r: f"{_v(r, 'km_from_home'):,.0f} km from the home city",
    "km_from_previous": lambda r: f"{_v(r, 'km_from_previous'):,.0f} km from the previous transaction",
    "speed_kmh": lambda r: f"Implied travel speed of {_v(r, 'speed_kmh'):,.0f} km/h",
    "merchant_tx_count": lambda r: f"Merchant or payee with {_v(r, 'merchant_tx_count'):,.0f} earlier transactions",
    "merchant_tx_24h": lambda r: f"Merchant or payee received {_v(r, 'merchant_tx_24h'):,.0f} transactions in 24 hours",
    "merchant_tx_7d": lambda r: f"Merchant or payee received {_v(r, 'merchant_tx_7d'):,.0f} transactions in 7 days",
    "amount_to_merchant_mean": lambda r: f"{_v(r, 'amount_to_merchant_mean'):.1f}x the merchant's average amount",
    "merchant_age_days": lambda r: "Merchant or payee first seen " + (f"{_v(r, 'merchant_age_days'):.0f} days ago" if _v(r, "merchant_age_days") >= 1 else "less than a day ago"),
}


def contributions(model, X: np.ndarray, typical: np.ndarray) -> np.ndarray:
    if model.name == "xgboost":
        from xgboost import DMatrix
        booster = model.model.steps[-1][1].get_booster()
        return booster.predict(DMatrix(X), pred_contribs=True)[:, :-1]
    base = model.scores(X)
    out = np.zeros_like(X, dtype=np.float64)
    for j in range(X.shape[1]):
        changed = X.copy()
        changed[:, j] = typical[j]
        out[:, j] = base - model.scores(changed)
    return out


def reasons(model, X: np.ndarray, typical: np.ndarray, top: int = 3) -> list[list[str]]:
    if len(X) == 0:
        return []
    result = []
    for row, contribution in zip(X, contributions(model, X, typical), strict=True):
        texts: list[str] = []
        for j in np.argsort(-contribution):
            if contribution[j] <= 0 or len(texts) == top:
                break
            name = FEATURES[j]
            if name.startswith("src_") or np.isnan(row[j]):
                continue
            text = REASONS[name](row)
            if text not in texts:
                texts.append(text)
        result.append(texts + [None] * (top - len(texts)))
    return result
