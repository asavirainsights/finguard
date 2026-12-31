"""Data quality framework: six dimensions, a weighted 0-100 score, and threshold alerts.

  completeness  share of required and descriptive values that are present
  validity      share of records with a usable amount, timestamp, type and customer
  uniqueness    share of records that are not repeated deliveries
  timeliness    share of records that arrive in the drop covering their event time
  schema        1.0 if the columns match the registry, 0.5 for additions, 0 for removals
  distribution  1 - PSI / 0.5 (clipped), PSI of log10(amount) against the source's first batch
"""
from __future__ import annotations

import json
import math

from finguard.config import Settings
from finguard.ingestion.bronze import LINEAGE
from finguard.orchestration.ops import OpsStore, now

BINS = 12  # log10(amount + 1) in steps of 0.5
DUPLICATES = "('DUPLICATE_IN_BATCH','DUPLICATE_OF_EARLIER_BATCH')"


def psi(expected: list[float], actual: list[float]) -> float:
    """Population stability index. Below 0.1 is usually read as stable, above 0.25 as shifted."""
    e_total, a_total = sum(expected) or 1, sum(actual) or 1
    total = 0.0
    for e, a in zip(expected, actual, strict=True):
        e, a = max(e / e_total, 1e-4), max(a / a_total, 1e-4)
        total += (a - e) * math.log(a / e)
    return total


def _histogram(con, table: str) -> list[int]:
    rows = dict(con.execute(f"""SELECT least({BINS - 1}, floor(log10(amount::DOUBLE + 1) * 2))::INT AS b, count(*)
                                FROM {table} WHERE amount >= 0 GROUP BY b""").fetchall())
    return [int(rows.get(i, 0)) for i in range(BINS)]


def measure(con, table: str, drop_date: str, drop_days: int, descriptive: list[str]) -> dict[str, float]:
    """Record-level pass rates. `table` is `validated` (as delivered) or a Silver batch."""
    fields = ["transaction_id", "customer_id", "amount", "event_ts", "merchant_id", *descriptive]
    present = " + ".join(f"count({f})" for f in fields)
    return dict(zip(
        ("rows", "completeness", "validity", "uniqueness", "timeliness"),
        con.execute(f"""SELECT count(*), ({present}) / (count(*) * {len(fields)}.0),
            avg((rejection_reason IS NULL OR rejection_reason IN {DUPLICATES})::INT),
            1 - avg((coalesce(rejection_reason, '') IN {DUPLICATES})::INT),
            coalesce(avg((event_ts >= DATE '{drop_date}' - {drop_days})::INT) FILTER (event_ts < DATE '{drop_date}'), 0)
            FROM {table}""").fetchall()[0], strict=True))


def schema_check(ops: OpsStore, source: str, columns: list[str]) -> tuple[float, str]:
    current = [c for c in columns if c not in LINEAGE]
    known = ops.get_json("schema_registry", source, "columns")
    if known is None:
        ops.upsert("schema_registry", source=source, columns=json.dumps(current), version=1, updated_at=now())
        return 1.0, "registered"
    added, removed = sorted(set(current) - set(known)), sorted(set(known) - set(current))
    if not added and not removed:
        return 1.0, "unchanged"
    if added:
        version = ops.query("SELECT version FROM schema_registry WHERE source=?", (source,))[0]["version"]
        ops.upsert("schema_registry", source=source, columns=json.dumps(sorted(set(known) | set(current))),
                   version=version + 1, updated_at=now())
    return (0.0 if removed else 0.5), f"added={added} removed={removed}"


def assess_batch(con, ops: OpsStore, settings: Settings, source: str, batch_id: str, drop_date: str) -> float:
    """Scores the batch as delivered and again after the Silver rules. Returns the delivered score."""
    cfg, days = settings["quality"], settings["calendar"]["drop_days"]
    descriptive = {"paysim": [], "banksim": ["merchant_category"]}.get(source, ["merchant_category", "city", "channel"])
    con.execute("CREATE OR REPLACE TEMP VIEW accepted AS SELECT * FROM validated WHERE rejection_reason IS NULL")
    columns = [r[0] for r in con.execute("DESCRIBE bronze_batch").fetchall()]

    previous = ops.query("SELECT pass_rate, detail FROM quality_results WHERE batch_id=? AND layer='bronze' AND check_name='schema'", (batch_id,))
    schema = (previous[0]["pass_rate"], previous[0]["detail"]) if previous else schema_check(ops, source, columns)
    histogram = _histogram(con, "accepted")
    reference = ops.get_json("distribution_reference", source, "histogram")
    if reference is None:
        ops.upsert("distribution_reference", source=source, histogram=json.dumps(histogram), batch_id=batch_id)
        reference = histogram
    shift = psi(reference, histogram)

    delivered = 0.0
    for layer, table in (("bronze", "validated"), ("silver", "accepted")):
        m = measure(con, table, drop_date, days, descriptive)
        rates = {k: float(m[k] or 0) for k in ("completeness", "validity", "uniqueness", "timeliness")}
        rates["schema"] = schema[0] if layer == "bronze" else 1.0   # Silver always has the canonical schema
        rates["distribution"] = max(0.0, 1 - shift / 0.5)
        score = 100 * sum(cfg["weights"][k] * v for k, v in rates.items()) / sum(cfg["weights"].values())
        details = {"schema": schema[1], "distribution": f"psi={shift:.4f}"}
        for name, rate in rates.items():
            ops.upsert("quality_results", batch_id=batch_id, layer=layer, source=source, drop_date=drop_date,
                       check_name=name, pass_rate=rate, detail=details.get(name))
        ops.upsert("quality_scores", batch_id=batch_id, layer=layer, source=source, drop_date=drop_date,
                   rows=int(m["rows"]), score=score)
        if layer == "bronze":
            delivered = score
            _alerts(ops, cfg, rates, score, source, batch_id, drop_date, details)
    return delivered


def _alerts(ops, cfg, rates, score, source, batch_id, drop_date, details) -> None:
    ops.con.execute("DELETE FROM quality_alerts WHERE batch_id=?", (batch_id,))
    checks = [(k, v, cfg["thresholds"][k]) for k, v in rates.items()] + [("overall_score", score, cfg["min_score"])]
    for name, observed, limit in checks:
        if observed < limit:
            ops.upsert("quality_alerts", batch_id=batch_id, check_name=name, source=source, drop_date=drop_date,
                       observed=observed, threshold=limit,
                       message=f"{name} {observed:.4g} is below {limit:g}. {details.get(name) or ''}".strip())


def freshness(ops: OpsStore, latest_event: str | None, drop_date: str) -> float | None:
    """Hours between the newest event and the drop date."""
    from datetime import datetime
    if not latest_event:
        return None
    return (datetime.fromisoformat(drop_date) - datetime.fromisoformat(latest_event)).total_seconds() / 3600
