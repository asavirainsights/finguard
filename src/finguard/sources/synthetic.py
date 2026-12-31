"""Synthetic bank: customers, merchants, legitimate behaviour and seven fraud scenarios.

Legitimate customers also travel, change phones, mistype PINs, go on shopping sprees and make
large purchases, so no single signal separates fraud perfectly. The results on this data still
only show that a model can recover patterns that were programmed here; see docs/limitations.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from finguard.sources.reference import CATEGORIES, CITIES

SCENARIOS = (
    "amount_spike", "velocity_burst", "unusual_location", "behaviour_shift",
    "failed_then_success", "suspicious_merchant", "account_takeover",
)
CORE_TYPES = ("TRANSFER", "WITHDRAWAL", "BILL_PAYMENT", "DEPOSIT")
N_CAT, N_CITY = len(CATEGORIES), len(CITIES)
LOCAL_PER_BUCKET, ONLINE_PER_CAT, N_ROGUE = 3, 12, 8
DAY = 86_400


@dataclass
class BankConfig:
    customers: int = 3200
    weeks: int = 27
    start: str = "2025-01-01"
    seed: int = 42
    tx_per_customer_day: float = 0.75
    episodes_per_1000_customers_week: float = 1.4   # per scenario
    scenarios: tuple[str, ...] = field(default=SCENARIOS)
    amount_scale: float = 1.0        # drift: multiplies legitimate purchase amounts
    online_shift: float = 0.0        # drift: moves this share of in-store purchases online
    device_change_rate: float = 0.25  # share of customers who change phone during the period
    prefix: str = "FG"

    @property
    def days(self) -> int:
        return self.weeks * 7


@dataclass
class Bank:
    transactions: pd.DataFrame
    customers: pd.DataFrame
    merchants: pd.DataFrame


def _customers(cfg: BankConfig, rng: np.random.Generator) -> pd.DataFrame:
    n = cfg.customers
    segment = rng.choice(["retail", "student", "premium", "business"], n, p=[0.62, 0.18, 0.12, 0.08])
    factor = pd.Series(segment).map({"retail": 1.0, "student": 0.55, "premium": 2.4, "business": 1.8}).to_numpy()
    return pd.DataFrame({
        "customer_id": [f"C{i:06d}" for i in range(n)],
        "segment": segment,
        "age_band": rng.choice(["18-25", "26-35", "36-45", "46-55", "56-65", "66+"], n, p=[.16, .26, .22, .16, .12, .08]),
        "home": rng.choice(N_CITY, n, p=_zipf(N_CITY, 0.6)),
        "spend": factor * rng.lognormal(0, 0.35, n),
        "activity": rng.gamma(4, 1 / 4, n),
        "device_change": np.where(rng.random(n) < cfg.device_change_rate, rng.uniform(0, cfg.days * DAY, n), np.inf),
        "move_day": np.where(rng.random(n) < 0.04, 1, 0),
    })


def _zipf(n: int, s: float) -> np.ndarray:
    w = 1 / np.arange(1, n + 1) ** s
    return w / w.sum()


def _merchants() -> pd.DataFrame:
    cats, cities = CATEGORIES["category"].to_numpy(), CITIES["city"].to_numpy()
    rows = [(f"M{c:02d}{y:02d}{k}", cats[c], cities[y])
            for c in range(N_CAT) for y in range(N_CITY) for k in range(LOCAL_PER_BUCKET)]
    rows += [(f"W{c:02d}{k:02d}", cats[c], "Online") for c in range(N_CAT) for k in range(ONLINE_PER_CAT)]
    rows += [(f"R{k:02d}", cats[k % N_CAT], "Online") for k in range(N_ROGUE)]
    return pd.DataFrame(rows, columns=["merchant_id", "category", "city"])


def _hours(rng: np.random.Generator, n: int) -> np.ndarray:
    peak = rng.choice(3, n, p=[0.35, 0.45, 0.20])
    h = np.where(peak == 0, rng.normal(12.5, 2.2, n), np.where(peak == 1, rng.normal(18.5, 2.3, n), rng.uniform(0, 24, n)))
    return np.mod(h, 24) * 3600


def _legitimate(cfg: BankConfig, cust: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    counts = rng.poisson(cfg.tx_per_customer_day * cfg.days * cust["activity"])
    c = np.repeat(np.arange(len(cust)), counts)
    n = len(c)
    t = rng.integers(0, cfg.days, n) * DAY + _hours(rng, n)
    # Shopping sprees: some transactions are pulled next to another one of the same customer.
    spree = rng.random(n) < 0.03
    prev = np.maximum(np.arange(n) - 1, 0)
    t = np.where(spree & (c[prev] == c), t[prev] + rng.uniform(60, 2400, n), t)

    kind = rng.choice(["PURCHASE", "WITHDRAWAL", "TRANSFER", "BILL_PAYMENT"], n, p=[.76, .08, .08, .08])
    purchase = kind == "PURCHASE"
    cat = rng.choice(N_CAT, n, p=CATEGORIES["share"] / CATEGORIES["share"].sum())
    online = purchase & (rng.random(n) < np.clip(CATEGORIES["online_share"].to_numpy()[cat] + cfg.online_shift, 0, 1))
    spend = cust["spend"].to_numpy()[c]
    amount = CATEGORIES["typical_amount"].to_numpy()[cat] * spend * rng.lognormal(0, 0.55, n) * cfg.amount_scale
    amount = np.where(rng.random(n) < 0.012, amount * rng.uniform(4, 14, n), amount)
    amount = np.where(kind == "WITHDRAWAL", np.ceil(rng.lognormal(4.2, 0.6, n) * spend / 20) * 20, amount)
    amount = np.where(kind == "TRANSFER", rng.lognormal(4.9, 0.9, n) * spend, amount)
    amount = np.where(kind == "BILL_PAYMENT", rng.lognormal(4.2, 0.5, n) * spend, amount)

    home = cust["home"].to_numpy()[c]
    city = _travel(cfg, cust, c, t, home, rng)
    in_person = (purchase & ~online) | (kind == "WITHDRAWAL")
    city = np.where(in_person, city, home)
    df = _frame(c, t, kind, amount, cat, city, online, rng)
    df["scenario"] = None

    salary = _salaries(cfg, cust, rng)
    # Mistyped PINs and insufficient funds: a decline, usually followed by success.
    df["status"] = np.where(rng.random(n) < 0.022, "DECLINED", "APPROVED")
    retry = df[df["status"] == "DECLINED"].copy()
    retry = retry.loc[retry.index.repeat(rng.integers(1, 3, len(retry)))]
    retry["t"] += rng.uniform(20, 400, len(retry))
    retry["status"] = np.where(rng.random(len(retry)) < 0.75, "APPROVED", "DECLINED")
    return pd.concat([df, retry, salary], ignore_index=True)


def _travel(cfg, cust, c, t, home, rng) -> np.ndarray:
    trips = pd.DataFrame({"c": np.repeat(np.arange(len(cust)), rng.poisson(cfg.days / 120, len(cust)))})
    if trips.empty:
        return home
    trips["start"] = rng.uniform(0, cfg.days * DAY, len(trips))
    trips["end"] = trips["start"] + rng.uniform(2, 8, len(trips)) * DAY
    trips["dest"] = rng.integers(0, N_CITY, len(trips))
    left = pd.DataFrame({"c": c, "t": t, "i": np.arange(len(c))}).sort_values("t")
    m = pd.merge_asof(left, trips.sort_values("start"), left_on="t", right_on="start", by="c").sort_values("i")
    away = (m["t"] <= m["end"]).to_numpy()
    return np.where(away, m["dest"].fillna(0).to_numpy(), home).astype(int)


def _salaries(cfg, cust, rng) -> pd.DataFrame:
    months = cfg.days // 30 + 1      # the caller drops events after the last day
    c = np.repeat(np.arange(len(cust)), months)
    payday = rng.integers(0, 28, len(cust))[c]
    t = (np.tile(np.arange(months) * 30, len(cust)) + payday) * DAY + rng.uniform(6, 10, len(c)) * 3600
    amount = 1900 * cust["spend"].to_numpy()[c] * rng.lognormal(0, 0.05, len(c))
    home = cust["home"].to_numpy()[c]
    df = _frame(c, t, np.full(len(c), "DEPOSIT", dtype=object), amount, np.zeros(len(c), int), home, np.zeros(len(c), bool), rng)
    df["status"], df["scenario"] = "APPROVED", None
    return df


def _frame(c, t, kind, amount, cat, city, online, rng) -> pd.DataFrame:
    n = len(c)
    kind = np.asarray(kind, dtype=object)
    names = CATEGORIES["category"].to_numpy()
    local_ids = np.char.add(np.char.add(np.char.add("M", np.char.zfill(cat.astype(str), 2)),
                                        np.char.zfill(np.asarray(city).astype(str), 2)),
                            rng.choice(LOCAL_PER_BUCKET, n, p=[.55, .3, .15]).astype(str))
    web_ids = np.char.add(np.char.add("W", np.char.zfill(cat.astype(str), 2)),
                          np.char.zfill(rng.choice(ONLINE_PER_CAT, n, p=_zipf(ONLINE_PER_CAT, 1)).astype(str), 2))
    # Each customer pays the same few people and billers most of the time.
    payee = np.char.add("P", np.char.zfill(((np.asarray(c) * 37 + rng.choice(6, n, p=_zipf(6, 1)) * 101) % 9973).astype(str), 5))
    biller = np.char.add("B", np.char.zfill((np.asarray(c) % 40).astype(str), 3))
    purchase = kind == "PURCHASE"
    merchant = np.where(purchase, np.where(online, web_ids, local_ids),
                        np.where(kind == "TRANSFER", payee, np.where(kind == "BILL_PAYMENT", biller, "BANK")))
    category = np.where(purchase, names[cat], np.where(kind == "TRANSFER", "transfer", np.where(kind == "BILL_PAYMENT", "bills", "banking")))
    channel = np.where(purchase, np.where(online, "ONLINE", "POS"),
                       np.where(kind == "WITHDRAWAL", "ATM", np.where(kind == "DEPOSIT", "BRANCH", "MOBILE_APP")))
    return pd.DataFrame({
        "c": c, "t": t, "transaction_type": kind, "amount": amount, "merchant_id": merchant,
        "merchant_category": category, "channel": channel, "city_idx": np.asarray(city, dtype=int), "device_kind": "own",
    })


def _fraud(cfg: BankConfig, cust: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    per_scenario = max(1, int(rng.poisson(cfg.episodes_per_1000_customers_week * cfg.customers / 1000 * cfg.weeks)))
    spend_all, home_all = cust["spend"].to_numpy(), cust["home"].to_numpy()
    names = CATEGORIES["category"].to_numpy()
    cat_id = {n: i for i, n in enumerate(names)}
    rows: list[dict] = []

    def add(c, t, kind, amount, cat, city, channel, merchant, scenario, status="APPROVED", device="own"):
        rows.append(dict(c=c, t=t, transaction_type=kind, amount=max(1.0, amount), merchant_id=merchant,
                         merchant_category=cat, channel=channel, city_idx=int(city), device_kind=device,
                         status=status, scenario=scenario))

    def web(cat):
        return f"W{cat_id[cat]:02d}{rng.integers(ONLINE_PER_CAT):02d}"

    for scenario in cfg.scenarios:
        for _ in range(per_scenario):
            c = int(rng.integers(len(cust)))
            s, home = spend_all[c], home_all[c]
            t = rng.uniform(1, cfg.days) * DAY    # episodes may be cut off by the end of the period
            new_device = "new" if rng.random() < 0.55 else "own"
            if scenario == "amount_spike":
                cat = str(rng.choice(["electronics", "jewellery", "travel", "home"]))
                typical = CATEGORIES["typical_amount"][cat_id[cat]]
                add(c, t, "PURCHASE", typical * s * rng.uniform(2.5, 12), cat, home, "ONLINE", web(cat), scenario, device=new_device)
            elif scenario == "velocity_burst":
                cat = str(rng.choice(["digital_goods", "gaming", "entertainment", "clothing"]))
                m = web(cat)
                for _k in range(rng.integers(4, 12)):
                    t += rng.exponential(200)
                    add(c, t, "PURCHASE", rng.lognormal(3.4, 0.6), cat, home, "ONLINE", m, scenario, device=new_device)
            elif scenario == "unusual_location":
                city = (home + rng.integers(1, N_CITY)) % N_CITY
                for _k in range(rng.integers(1, 4)):
                    t += rng.uniform(300, 5400)
                    if rng.random() < 0.5:
                        add(c, t, "WITHDRAWAL", 20 * rng.integers(8, 40), "banking", city, "ATM", "BANK", scenario)
                    else:
                        cat = str(rng.choice(["electronics", "clothing", "jewellery", "fuel"]))
                        add(c, t, "PURCHASE", CATEGORIES["typical_amount"][cat_id[cat]] * rng.uniform(0.8, 3), cat, city,
                            "POS", f"M{cat_id[cat]:02d}{city:02d}{rng.integers(3)}", scenario)
            elif scenario == "behaviour_shift":
                for _k in range(rng.integers(4, 10)):
                    t += rng.uniform(1800, 40000)
                    cat = str(rng.choice(["gaming", "jewellery", "digital_goods", "electronics"]))
                    add(c, t, "PURCHASE", CATEGORIES["typical_amount"][cat_id[cat]] * s * rng.uniform(1.2, 4), cat, home,
                        "ONLINE", web(cat), scenario, device=new_device)
            elif scenario == "failed_then_success":
                cat = str(rng.choice(["electronics", "travel", "clothing"]))
                m, amount = web(cat), CATEGORIES["typical_amount"][cat_id[cat]] * s * rng.uniform(1.5, 5)
                fails = int(rng.integers(3, 8))
                for k in range(fails + int(rng.integers(1, 3))):
                    t += rng.uniform(15, 120)
                    add(c, t, "PURCHASE", amount, cat, home, "ONLINE", m, scenario,
                        status="DECLINED" if k < fails else "APPROVED", device=new_device)
            elif scenario == "suspicious_merchant":
                k = int(rng.integers(N_ROGUE))
                window = (cfg.days / N_ROGUE) * DAY           # each rogue merchant is active for one period
                t = (k + rng.random()) * window
                for _j in range(rng.integers(3, 7)):          # several victims at the same merchant
                    v = int(rng.integers(len(cust)))
                    add(v, t + rng.uniform(0, 36 * 3600), "PURCHASE", float(rng.choice([49.0, 99.0, 150.0, 199.0, 250.0])),
                        names[k % N_CAT], home_all[v], "ONLINE", f"R{k:02d}", scenario)
            elif scenario == "account_takeover":
                t = np.floor(t / DAY) * DAY + rng.uniform(0, 6 if rng.random() < 0.6 else 24) * 3600
                city = (home + rng.integers(1, N_CITY)) % N_CITY if rng.random() < 0.7 else home
                payee = f"P{rng.integers(90000, 99999)}"
                for _k in range(rng.integers(2, 6)):
                    t += rng.uniform(60, 1500)
                    add(c, t, "TRANSFER", rng.lognormal(6.1, 0.6) * s, "transfer", city, "MOBILE_APP", payee, scenario, device="new")
    return pd.DataFrame(rows)


def generate(cfg: BankConfig) -> Bank:
    rng = np.random.default_rng(cfg.seed)
    cust = _customers(cfg, rng)
    parts = [_legitimate(cfg, cust, rng)]
    fraud = _fraud(cfg, cust, rng)
    if not fraud.empty:
        parts.append(fraud)
    df = pd.concat(parts, ignore_index=True)
    df = df[(df["t"] >= 0) & (df["t"] < cfg.days * DAY - 1)].copy()
    df["amount"] = df["amount"].clip(1, 90_000).round(2)
    df["t"] = np.floor(df["t"]).astype("int64")
    df = df.sort_values(["t", "c", "amount"], kind="stable").reset_index(drop=True)
    df["transaction_id"] = [f"{cfg.prefix}{i:09d}" for i in range(len(df))]
    df["event_ts"] = pd.Timestamp(cfg.start) + pd.to_timedelta(df["t"], unit="s")
    df["customer_id"] = cust["customer_id"].to_numpy()[df["c"]]
    df["is_fraud"] = df["scenario"].notna()
    _devices(df, cust, rng)
    _balances(df, cust, rng)
    df["city"] = CITIES["city"].to_numpy()[df["city_idx"]]
    df["country"] = CITIES["country"].to_numpy()[df["city_idx"]]
    keep = ["transaction_id", "customer_id", "transaction_type", "amount", "event_ts", "merchant_id", "merchant_category",
            "channel", "status", "balance_before", "balance_after", "city", "country", "device_id", "device_type",
            "is_fraud", "scenario"]
    cust["home_city"] = CITIES["city"].to_numpy()[cust["home"]]
    return Bank(df[keep], cust[["customer_id", "segment", "age_band", "home_city", "move_day"]], _merchants())


def _devices(df: pd.DataFrame, cust: pd.DataFrame, rng) -> None:
    phone = np.where(df["t"] > cust["device_change"].to_numpy()[df["c"]], "B", "A")
    n = len(df)
    in_person = df["channel"].isin(["POS", "ATM"]).to_numpy()
    branch = (df["channel"] == "BRANCH").to_numpy()
    desktop = (df["channel"] == "ONLINE").to_numpy() & (rng.random(n) < 0.25)
    base = df["customer_id"].to_numpy().astype(str)
    own = np.where(desktop, np.char.add(base, "-PC"), np.char.add(np.char.add(base, "-PH"), phone))
    stranger = np.char.add("X-", (df["c"].to_numpy() * 1000 + df["t"].to_numpy() // DAY).astype(str))
    device = np.where(in_person, np.char.add(base, "-CARD"), np.where(df["device_kind"] == "new", stranger, own)).astype(object)
    device[branch] = None
    df["device_id"] = device
    kind = np.where(in_person, "card", np.where(desktop, "desktop", "mobile")).astype(object)
    kind[branch] = None
    df["device_type"] = kind


def _balances(df: pd.DataFrame, cust: pd.DataFrame, rng) -> None:
    signed = np.where(df["status"] != "APPROVED", 0, np.where(df["transaction_type"] == "DEPOSIT", df["amount"], -df["amount"]))
    s = pd.Series(signed, index=df.index)
    running = s.groupby(df["c"]).cumsum()
    lowest = running.groupby(df["c"]).transform("min").clip(upper=0)
    opening = -lowest + (rng.lognormal(6.5, 0.8, len(cust)) * cust["spend"].to_numpy())[df["c"]]
    df["balance_after"] = (opening + running).round(2)
    df["balance_before"] = (df["balance_after"] - s).round(2)
