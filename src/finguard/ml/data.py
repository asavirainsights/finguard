"""Feature access and chronological splits."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from finguard.config import Settings

FEATURES = [
    "amount", "log_amount", "is_round_amount", "amount_to_balance", "balance_before", "hour", "day_of_week", "is_night",
    "is_transfer", "is_withdrawal", "is_online", "is_mobile_app", "is_declined",
    "cust_tx_count", "cust_tx_1h", "cust_tx_24h", "cust_tx_7d", "cust_amount_24h", "cust_amount_7d",
    "cust_declined_1h", "cust_declined_24h", "amount_to_cust_mean", "amount_zscore", "hours_since_last",
    "is_new_device", "is_new_merchant", "is_new_category", "is_new_city", "km_from_home", "km_from_previous", "speed_kmh",
    "merchant_tx_count", "merchant_tx_24h", "merchant_tx_7d", "amount_to_merchant_mean", "merchant_age_days",
    "src_paysim", "src_banksim",
]
DOMAINS = ("finbank", "paysim", "banksim")
SPLITS = ("train", "validation", "test")


@dataclass
class Dataset:
    X: np.ndarray
    y: np.ndarray
    key: np.ndarray
    ts: np.ndarray
    domain: np.ndarray
    split: np.ndarray
    weight: np.ndarray

    def take(self, mask: np.ndarray) -> Dataset:
        return Dataset(*(getattr(self, f)[mask] for f in ("X", "y", "key", "ts", "domain", "split", "weight")))

    def part(self, name: str) -> Dataset:
        return self.take(self.split == name)


def split_boundaries(con, settings: Settings) -> dict[str, tuple]:
    """Time boundaries per domain: oldest 60% train, next 20% validation, newest 20% test.

    Boundaries are per domain because the public datasets cover different simulated periods.
    Their customers and merchants do not overlap, so nothing leaks between domains.
    """
    a = settings["ml"]["train_fraction"]
    b = a + settings["ml"]["validation_fraction"]
    rows = con.execute(f"""SELECT domain, quantile_disc(event_ts, {a}), quantile_disc(event_ts, {b}), max(event_ts)
                           FROM fact_transactions WHERE is_fraud_label IS NOT NULL GROUP BY domain""").fetchall()
    return {d: (t1, t2, end) for d, t1, t2, end in rows}


def split_case(boundaries: dict[str, tuple], domain: str = "f.domain", ts: str = "f.event_ts") -> str:
    """SQL for the split of a row. Events after the training snapshot are 'live'."""
    whens = " ".join(
        f"WHEN {domain}='{d}' THEN CASE WHEN {ts} < TIMESTAMP '{t1}' THEN 'train' WHEN {ts} < TIMESTAMP '{t2}' THEN 'validation' "
        f"WHEN {ts} <= TIMESTAMP '{end}' THEN 'test' ELSE 'live' END" for d, (t1, t2, end) in boundaries.items())
    return f"CASE {whens} ELSE 'live' END" if whens else "'live'"


def load_dataset(con, settings: Settings, boundaries: dict[str, tuple], sample_train: bool = True) -> Dataset:
    """Loads labelled rows as float32. Training keeps all frauds and samples legitimate rows by key hash;
    sampled rows carry a weight so that probabilities still refer to the true base rate."""
    case, limit = split_case(boundaries), settings["ml"]["max_train_rows"]
    n = con.execute(f"SELECT count(*) FROM fact_transactions f WHERE is_fraud_label IS NOT NULL AND {case}='train'").fetchall()[0][0]
    keep = min(1.0, limit / max(1, n)) if sample_train else 1.0
    threshold = int(keep * 10_000)
    cols = ", ".join(f"x.{c}" for c in FEATURES)
    data = con.execute(f"""
        SELECT {cols}, f.is_fraud_label::TINYINT AS y, f.transaction_key AS k, epoch(f.event_ts)::BIGINT AS ts, f.domain AS d, {case} AS s
        FROM fact_transactions f JOIN transaction_features x USING (transaction_key)
        WHERE f.is_fraud_label IS NOT NULL AND ({case} <> 'train' OR f.is_fraud_label OR f.transaction_key % 10000 < {threshold})
        ORDER BY f.event_ts, f.transaction_key""").fetchnumpy()

    def plain(name, dtype):
        v = data[name]
        if isinstance(v, np.ma.MaskedArray):
            v = v.astype(dtype).filled(np.nan) if np.issubdtype(dtype, np.floating) else v.data
        return np.asarray(v, dtype=dtype)

    X = np.empty((len(data["y"]), len(FEATURES)), dtype=np.float32)
    for j, name in enumerate(FEATURES):
        X[:, j] = plain(name, np.float32)
        del data[name]
    y, split = plain("y", np.int8), np.asarray(data["s"]).astype(str)
    weight = np.where((split == "train") & (y == 0), 1 / (threshold / 10_000), 1.0).astype(np.float32)
    return Dataset(X, y, plain("k", np.int64), plain("ts", np.int64), np.asarray(data["d"]).astype(str), split, weight)
