"""Creates landing files: what each source system would deliver, one file per weekly drop.

Four transaction feeds with different formats:
  core_banking  CSV, own column names, local timestamps
  card_gateway  JSON lines, epoch-millisecond timestamps, gains a column half-way (schema change)
  paysim        CSV, columns as published
  banksim       CSV, columns as published (values wrapped in single quotes)
plus customer master snapshots. Public files keep their published columns; only record_id, the
row number in the published file, is added so every record can be traced back.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from finguard.config import Settings
from finguard.sources.synthetic import CORE_TYPES, Bank, BankConfig, generate
from finguard.storage.warehouse import scratch

log = logging.getLogger("finguard.landing")
PAYSIM_FILE = "paysim/x/PS_20174392719_1491204439457_log.csv"
BANKSIM_FILE = "banksim/x/bs140513_032310.csv"

DIRT_REJECT = ("missing_amount", "text_amount", "negative_amount", "bad_timestamp", "future_timestamp",
               "missing_customer", "unknown_type")
DIRT_REPAIR = ("lowercase_type", "padded_city", "comma_amount", "missing_category")


def bank_config(settings: Settings, **extra) -> BankConfig:
    s, cal = settings["synthetic"], settings["calendar"]
    return BankConfig(**{**dict(customers=s["customers"], weeks=cal["weeks"], start=cal["start"], seed=s["seed"],
                                tx_per_customer_day=s["tx_per_customer_day"],
                                episodes_per_1000_customers_week=s["episodes_per_1000_customers_week"]), **extra})


def inject_dirt(df: pd.DataFrame, settings: Settings, rng: np.random.Generator) -> pd.DataFrame:
    """Adds delivery problems. Returns raw string columns plus `dirt`, the ground truth for E5."""
    s, n = settings["synthetic"], len(df)
    out = df.copy()
    out["dirt"] = None
    dirty = rng.random(n) < s["dirty_rate"]
    out.loc[dirty, "dirt"] = rng.choice(DIRT_REJECT + DIRT_REPAIR, int(dirty.sum()))
    out["raw_amount"] = out["amount"].map(lambda v: f"{v:.2f}").astype(object)
    out["raw_ts"] = out["event_ts"]
    out["ts_text"] = None

    def mask(kind: str) -> pd.Series:
        return out["dirt"] == kind

    out.loc[mask("missing_amount"), "raw_amount"] = None
    out.loc[mask("text_amount"), "raw_amount"] = "N/A"
    out.loc[mask("negative_amount"), "raw_amount"] = "-" + out["raw_amount"].astype(str)
    comma = mask("comma_amount")
    out.loc[comma, "raw_amount"] = out.loc[comma, "amount"].map(lambda v: f"{v:,.2f}")
    out.loc[mask("bad_timestamp"), "ts_text"] = "0000-13-45"
    out.loc[mask("future_timestamp"), "raw_ts"] = out["raw_ts"] + pd.Timedelta(days=900)
    out.loc[mask("missing_customer"), "customer_id"] = None
    out.loc[mask("unknown_type"), "transaction_type"] = "???"
    low = mask("lowercase_type")
    out.loc[low, "transaction_type"] = out.loc[low, "transaction_type"].str.lower()
    pad = mask("padded_city")
    out.loc[pad, "city"] = "  " + out.loc[pad, "city"] + " "
    out.loc[mask("missing_category"), "merchant_category"] = None
    return out


def _drops(settings: Settings, arrival: pd.Series) -> pd.Series:
    """Drop k covers [start + 7k, start + 7k + 7) and is delivered at the end of that window."""
    start, step = pd.Timestamp(settings["calendar"]["start"]), settings["calendar"]["drop_days"]
    return (arrival - start).dt.days // step


def drop_date(settings: Settings, k: int) -> str:
    start, step = pd.Timestamp(settings["calendar"]["start"]), settings["calendar"]["drop_days"]
    return (start + pd.Timedelta(days=(k + 1) * step)).date().isoformat()


def land_bank(settings: Settings, bank: Bank | None = None) -> dict[str, int]:
    rng = np.random.default_rng(settings["synthetic"]["seed"] + 1)
    bank = bank or generate(bank_config(settings))
    s, weeks = settings["synthetic"], settings["calendar"]["weeks"]
    df = inject_dirt(bank.transactions, settings, rng)
    late = rng.random(len(df)) < s["late_rate"]
    arrival = df["event_ts"] + pd.to_timedelta(np.where(late, rng.uniform(1, 5, len(df)), 0), unit="D")
    df["drop"] = _drops(settings, arrival).clip(upper=weeks - 1)
    # Exact re-deliveries: most in the same file, some a week later.
    again = df[rng.random(len(df)) < s["duplicate_rate"]].copy()
    again["drop"] = (again["drop"] + (rng.random(len(again)) < 0.3)).clip(upper=weeks - 1)
    again["dirt"] = np.where(again["dirt"].isin(DIRT_REJECT), again["dirt"], "duplicate")
    df = pd.concat([df, again], ignore_index=True)

    truth_dir = settings.data_dir / "ground_truth"
    truth_dir.mkdir(parents=True, exist_ok=True)
    df[["transaction_id", "scenario", "dirt", "drop"]].to_parquet(truth_dir / "synthetic_truth.parquet", index=False)

    core = df["transaction_type"].str.upper().isin(CORE_TYPES)
    unknown = df["transaction_type"] == "???"
    core |= unknown & df["channel"].isin(["ATM", "BRANCH", "MOBILE_APP"])
    for k, part in df[core].groupby("drop"):
        _write_core(_folder(settings, int(k)) / "core_banking.csv", part)
    for k, part in df[~core].groupby("drop"):
        _write_gateway(_folder(settings, int(k)) / "card_gateway.jsonl", part, new_column=int(k) >= weeks // 2)
    _write_customers(settings, bank.customers, rng)
    return {"synthetic_rows": len(df)}


def _folder(settings: Settings, k: int) -> Path:
    path = settings.landing_dir / drop_date(settings, k)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_core(path: Path, d: pd.DataFrame) -> None:
    text = d["raw_ts"].dt.strftime("%Y-%m-%d %H:%M:%S")
    pd.DataFrame({
        "txn_ref": d["transaction_id"], "cust_no": d["customer_id"], "txn_type": d["transaction_type"],
        "amt": d["raw_amount"], "ccy": "USD", "txn_time": d["ts_text"].fillna(text), "counterparty": d["merchant_id"],
        "category": d["merchant_category"], "channel": d["channel"], "status": d["status"],
        "bal_before": d["balance_before"], "bal_after": d["balance_after"], "city": d["city"], "country": d["country"],
        "device_id": d["device_id"], "device_type": d["device_type"], "fraud_flag": np.where(d["is_fraud"], "Y", "N"),
    }).to_csv(path, index=False)


def _write_gateway(path: Path, d: pd.DataFrame, new_column: bool) -> None:
    millis = (d["raw_ts"].astype("int64") // (1_000_000 if d["raw_ts"].dt.unit == "ns" else 1_000)).astype(str)
    out = pd.DataFrame({
        "id": d["transaction_id"], "customer": d["customer_id"], "type": d["transaction_type"], "amount": d["raw_amount"],
        "currency": "USD", "ts_ms": d["ts_text"].fillna(millis), "merchant": d["merchant_id"], "mcc": d["merchant_category"],
        "entry_mode": d["channel"], "response": np.where(d["status"] == "APPROVED", "00", "05"),
        "balance_before": d["balance_before"].map("{:.2f}".format), "balance_after": d["balance_after"].map("{:.2f}".format),
        "city": d["city"], "country": d["country"], "device": d["device_id"], "device_type": d["device_type"],
        "chargeback": d["is_fraud"].map({True: "true", False: "false"}),
    })
    if new_column:
        out["wallet_provider"] = np.where(d["device_type"] == "mobile", "wallet", "none")
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for row in out.astype(object).where(out.notna(), None).to_dict("records"):
            fh.write(json.dumps(row) + "\n")


def _write_customers(settings: Settings, cust: pd.DataFrame, rng) -> None:
    from finguard.sources.reference import CITIES

    cols = ["customer_id", "segment", "age_band", "home_city"]
    mid = settings["calendar"]["weeks"] // 2
    start, step = pd.Timestamp(settings["calendar"]["start"]), settings["calendar"]["drop_days"]
    first = cust[cols].assign(snapshot_date=start.date().isoformat())
    second = cust[cols].copy()
    moved = cust["move_day"].to_numpy() == 1
    second.loc[moved, "home_city"] = rng.choice(CITIES["city"], int(moved.sum()))
    second["snapshot_date"] = (start + pd.Timedelta(days=mid * step)).date().isoformat()
    first.to_csv(_folder(settings, 0) / "customers.csv", index=False)
    second.to_csv(_folder(settings, mid) / "customers.csv", index=False)


def land_public(settings: Settings) -> dict[str, int]:
    """Split the published files into weekly drops, streaming through DuckDB."""
    con, cal, pub = scratch(settings), settings["calendar"], settings["public"]
    start, step = cal["start"], cal["drop_days"]
    counts: dict[str, int] = {}
    specs = {
        "paysim": (settings.raw_dir / PAYSIM_FILE, pub["paysim_percent"], "nameDest",
                   f"TIMESTAMP '{pub['paysim_start']}' + to_hours(CAST(step AS INTEGER) - 1)"),
        "banksim": (settings.raw_dir / BANKSIM_FILE, pub["banksim_percent"], "customer",
                    f"TIMESTAMP '{start}' + to_days(CAST(step AS INTEGER))"),
    }
    for source, (path, percent, key, event) in specs.items():
        if percent <= 0 or not path.exists():
            log.warning("%s skipped (file missing or percent=0): %s", source, path)
            continue
        con.execute(f"""CREATE OR REPLACE TEMP TABLE raw AS
            SELECT *, date_diff('day', TIMESTAMP '{start}', {event}) // {step} AS k FROM (
              SELECT row_number() OVER () AS record_id, * FROM read_csv('{path.as_posix()}', all_varchar=true, header=true, quote=''))
            WHERE ('0x' || substr(md5({key}), 1, 8))::BIGINT % 100 < {percent}""")
        for (k,) in con.execute("SELECT DISTINCT k FROM raw ORDER BY k").fetchall():
            target = _folder(settings, k) / f"{source}.csv"
            con.execute(f"COPY (SELECT * EXCLUDE (k) FROM raw WHERE k={k} ORDER BY record_id) TO '{target.as_posix()}' (HEADER, QUOTE '\"')")
        counts[source] = con.execute("SELECT count(*) FROM raw").fetchall()[0][0]
    return counts
