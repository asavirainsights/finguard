"""Performance monitoring and evidence-based lake optimisation.

The optimiser never assumes that a layout is better. It copies the Silver table, builds each
candidate layout, runs the same eight queries against all of them, and applies a layout to the
real table only if it was measured to be faster than the current one.
"""
from __future__ import annotations

import json
import shutil
import statistics
import time
from pathlib import Path

import psutil
from deltalake import DeltaTable, WriterProperties

from finguard.config import Settings
from finguard.orchestration.ops import OpsStore, now
from finguard.storage.lake import DeltaLakeStorage, scan_sql
from finguard.storage.warehouse import DuckDBWarehouse, scratch

SMALL_FILE_BYTES = 16 * 1024 * 1024
TARGET_FILE_BYTES = 64 * 1024 * 1024
LAYOUTS = ("as_loaded", "compacted", "z_ordered")

QUERIES = {
    "customer_history": "SELECT event_ts, amount, merchant_id FROM t WHERE customer_id = '{customer}' ORDER BY event_ts",
    "customer_30_days": "SELECT count(*), sum(amount) FROM t WHERE customer_id = '{customer}' AND event_ts >= TIMESTAMP '{end}' - INTERVAL 30 DAY",
    "merchant_profile": "SELECT count(*), avg(amount), count(DISTINCT customer_id) FROM t WHERE merchant_id = '{merchant}'",
    "transaction_lookup": "SELECT * FROM t WHERE transaction_id = '{transaction}'",
    "one_week_by_type": "SELECT transaction_type, count(*), sum(amount) FROM t WHERE event_ts >= TIMESTAMP '{end}' - INTERVAL 7 DAY GROUP BY 1 ORDER BY 1",
    "fraud_by_category": "SELECT merchant_category, count(*), count_if(is_fraud) FROM t GROUP BY 1 ORDER BY 1",
    "daily_fraud_trend": "SELECT event_ts::DATE d, count(*), sum(amount) FILTER (is_fraud) FROM t GROUP BY 1 ORDER BY 1",
    "top_customers": "SELECT customer_id, sum(amount) s FROM t WHERE source_system = 'card_gateway' GROUP BY 1 ORDER BY s DESC, 1 LIMIT 20",
}


def table_stats(settings: Settings, layer: str, table: str) -> dict | None:
    uri = settings.table_uri(layer, table)
    lake = DeltaLakeStorage()
    if not lake.exists(uri):
        return None
    files = [Path(f) for f in lake.files(uri)]
    sizes = [f.stat().st_size for f in files]
    on_disk = sum(f.stat().st_size for f in Path(uri).rglob("*") if f.is_file())
    return {"layer": layer, "table": table, "files": len(files), "small_files": sum(s < SMALL_FILE_BYTES for s in sizes),
            "bytes": sum(sizes), "average_file_bytes": sum(sizes) / max(1, len(sizes)), "bytes_on_disk_with_history": on_disk,
            "versions": lake.table(uri).version() + 1}


def lake_inventory(settings: Settings) -> list[dict]:
    tables = [("bronze", s) for s in ("core_banking", "card_gateway", "paysim", "banksim", "customers")]
    tables += [("silver", "transactions"), ("silver", "quarantine")]
    return [s for layer, t in tables if (s := table_stats(settings, layer, t))]


def recommendations(settings: Settings, inventory: list[dict], ops: OpsStore) -> list[dict]:
    """Rules that point at a measured symptom. Each one states its evidence."""
    out = []
    for t in inventory:
        name = f"{t['layer']}.{t['table']}"
        if t["files"] >= 8 and t["small_files"] / t["files"] > 0.5:
            out.append({"kind": "file_compaction", "target": name, "action": f"Compact {t['files']} files to about {max(1, round(t['bytes'] / TARGET_FILE_BYTES))}",
                        "evidence": f"{t['small_files']} of {t['files']} files are below 16 MB; average {t['average_file_bytes'] / 1e6:.2f} MB"})
        if t["bytes_on_disk_with_history"] > 1.5 * t["bytes"] and t["bytes_on_disk_with_history"] - t["bytes"] > 5e6:
            out.append({"kind": "storage", "target": name, "action": "Vacuum old table versions after the retention period",
                        "evidence": f"{(t['bytes_on_disk_with_history'] - t['bytes']) / 1e6:.0f} MB belong to replaced files"})
        if t["bytes"] > 1e9:
            out.append({"kind": "partitioning", "target": name, "action": "Partition by event month", "evidence": f"{t['bytes'] / 1e9:.1f} GB in one partition"})
    if not any(r["kind"] == "partitioning" for r in out):
        largest = max(inventory, key=lambda t: t["bytes"], default=None)
        if largest:
            out.append({"kind": "partitioning", "target": f"{largest['layer']}.{largest['table']}", "action": "Do not partition yet",
                        "evidence": f"Largest table is {largest['bytes'] / 1e6:.0f} MB; partitions would create small files"})
    stages = ops.query("""SELECT task, sum(duration_s) s FROM task_runs WHERE status='SUCCESS' AND run_id IN
                          (SELECT run_id FROM pipeline_runs WHERE status='SUCCESS' ORDER BY run_id DESC LIMIT 5) GROUP BY task ORDER BY s DESC""")
    if stages and (total := sum(r["s"] for r in stages)):
        top = stages[0]
        out.append({"kind": "incremental_processing", "target": f"stage {top['task']}", "action": "Optimise this stage first",
                    "evidence": f"{top['s'] / total:.0%} of processing time in the last five runs"})
    return out


def _parameters(con) -> dict:
    row = con.execute("""SELECT (SELECT customer_id FROM t WHERE domain='finbank' GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1 OFFSET 100),
        (SELECT merchant_id FROM t WHERE domain='finbank' AND merchant_id LIKE 'M%' GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1 OFFSET 50),
        (SELECT min(transaction_id) FROM t WHERE source_system='card_gateway'), (SELECT max(event_ts)::VARCHAR FROM t)""").fetchall()[0]
    return dict(zip(("customer", "merchant", "transaction", "end"), row, strict=True))


def _bytes_read(process: psutil.Process) -> int:
    """Bytes requested by read calls, cached or not. Linux keeps that in read_chars; its read_bytes counts
    only physical disk reads, which are zero with a warm cache. Windows read_bytes includes cached reads."""
    counters = process.io_counters()
    return getattr(counters, "read_chars", counters.read_bytes)


def benchmark(settings: Settings, layouts: dict[str, list[str]], repeats: int = 7) -> list[dict]:
    """Interleaved, warm-cache timings. Bytes come from the operating system's per-process read counter."""
    con = scratch(settings)
    con.execute("SET enable_external_file_cache=false")
    first = next(iter(layouts))
    con.execute(f"CREATE OR REPLACE VIEW t AS SELECT * FROM {scan_sql(layouts[first])}")
    params, process, out = _parameters(con), psutil.Process(), []
    for name, template in QUERIES.items():
        text, times, read, answers = template.format(**params), {k: [] for k in layouts}, {}, {}
        for r in range(repeats + 1):
            order = list(layouts) if r % 2 == 0 else list(layouts)[::-1]
            for layout in order:
                con.execute(f"CREATE OR REPLACE VIEW t AS SELECT * FROM {scan_sql(layouts[layout])}")
                before, t0 = _bytes_read(process), time.perf_counter()
                rows = con.execute(text).fetchall()
                elapsed = (time.perf_counter() - t0) * 1000
                if r:                                   # the first round only warms the file cache
                    times[layout].append(elapsed)
                read[layout] = _bytes_read(process) - before
                answers[layout] = [tuple(round(v, 6) if isinstance(v, float) else v for v in row) for row in rows]
        assert all(a == answers[first] for a in answers.values()), f"layouts disagree on {name}"
        for layout in layouts:
            out.append({"query": name, "layout": layout, "median_ms": statistics.median(times[layout]), "min_ms": min(times[layout]),
                        "max_ms": max(times[layout]), "bytes_read": read[layout], "files": len(layouts[layout]), "runs_ms": times[layout]})
    con.close()
    return out


def _writer() -> WriterProperties:
    return WriterProperties(compression="ZSTD", compression_level=3, max_row_group_size=122_880)


def build_layouts(settings: Settings, workdir: Path) -> dict[str, list[str]]:
    source, lake, layouts = Path(settings.table_uri("silver", "transactions")), DeltaLakeStorage(), {}
    for name in LAYOUTS:
        target = workdir / name
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target)
        apply_layout(target.as_posix(), name)
        layouts[name] = lake.files(target.as_posix())
    return layouts


def apply_layout(uri: str, layout: str) -> None:
    table = DeltaTable(uri)
    if layout == "compacted":
        table.optimize.compact(target_size=TARGET_FILE_BYTES, max_concurrent_tasks=1, writer_properties=_writer())
    elif layout == "z_ordered":
        table.optimize.z_order(["customer_id", "event_ts"], target_size=TARGET_FILE_BYTES, max_concurrent_tasks=1,
                               max_spill_size=700_000_000, writer_properties=_writer())


def total_ms(rows: list[dict], layout: str) -> float:
    return sum(r["median_ms"] for r in rows if r["layout"] == layout)


def optimize_lake(settings: Settings) -> dict:
    ops, workdir = OpsStore(settings.ops_path), settings.data_dir / "tmp" / "layouts"
    before = lake_inventory(settings)
    advice = recommendations(settings, before, ops)
    layouts = build_layouts(settings, workdir)
    rows = benchmark(settings, layouts)
    winner = min(LAYOUTS, key=lambda n: total_ms(rows, n))
    storage = {n: sum(Path(f).stat().st_size for f in files) for n, files in layouts.items()}
    uri = settings.table_uri("silver", "transactions")
    apply_layout(uri, winner)
    for t in before:                                    # other lake tables: plain compaction
        if (t["layer"], t["table"]) != ("silver", "transactions") and t["files"] >= 8:
            apply_layout(settings.table_uri(t["layer"], t["table"]), "compacted")
    for t in before:                                    # single local user, so no reader needs old versions
        DeltaTable(settings.table_uri(t["layer"], t["table"])).vacuum(retention_hours=0, enforce_retention_duration=False, dry_run=False)
    shutil.rmtree(workdir, ignore_errors=True)
    result = {"measured_at": now(), "applied_layout": winner, "queries": rows, "total_ms": {n: total_ms(rows, n) for n in LAYOUTS},
              "silver_bytes": storage, "files": {n: len(f) for n, f in layouts.items()}, "inventory_before": before,
              "inventory_after": lake_inventory(settings), "recommendations": advice}
    out = settings.data_dir / "performance"
    out.mkdir(parents=True, exist_ok=True)
    (out / "optimization.json").write_text(json.dumps(result, indent=1))
    for r in rows:
        ops.con.execute("INSERT INTO query_log(query_name, layout, duration_ms, rows, recorded_at) VALUES(?,?,?,?,?)",
                        (r["query"], r["layout"], r["median_ms"], r["files"], now()))
    return {k: result[k] for k in ("applied_layout", "total_ms", "silver_bytes", "files")}


WAREHOUSE_QUERIES = {
    "executive_kpis": "SELECT sum(transactions), sum(amount), sum(alerts) FROM mart_daily",
    "high_risk_customers": "SELECT customer_key, max(risk_score) r FROM fact_customer_risk GROUP BY 1 ORDER BY r DESC, 1 LIMIT 20",
    "category_star_join": """SELECT m.category, count(*), count_if(f.is_fraud_label) FROM fact_transactions f
                             JOIN dim_merchant m USING (merchant_key) GROUP BY 1 ORDER BY 1""",
    "hourly_star_join": "SELECT t.hour, count(*), sum(f.amount) FROM fact_transactions f JOIN dim_time t USING (time_key) GROUP BY 1 ORDER BY 1",
}


def warehouse_timings(settings: Settings, repeats: int = 5) -> list[dict]:
    out = []
    with DuckDBWarehouse(settings).connect(read_only=True) as con:
        for name, text in WAREHOUSE_QUERIES.items():
            times = []
            for _ in range(repeats):
                t0 = time.perf_counter()
                con.execute(text).fetchall()
                times.append((time.perf_counter() - t0) * 1000)
            out.append({"query": name, "median_ms": statistics.median(times)})
    return out
