"""Pipeline orchestrator: discovers files, runs stages with retries, records everything.

File states: DISCOVERED -> BRONZE -> SILVER -> GOLD, or REJECTED / DUPLICATE_FILE.
Each stage replaces its own output, and a file only advances after its stage committed, so a
restarted run continues where the last one stopped without duplicating records.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

from finguard.config import Settings
from finguard.ingestion import bronze
from finguard.orchestration.faults import FaultInjector
from finguard.orchestration.ops import OpsStore, now
from finguard.quality import checks
from finguard.storage.lake import lake_for, scan_sql
from finguard.storage.warehouse import DuckDBWarehouse, sql
from finguard.transform import gold, silver

log = logging.getLogger("finguard.pipeline")


class Pipeline:
    def __init__(self, settings: Settings, faults: FaultInjector | None = None):
        self.settings, self.faults = settings, faults or FaultInjector()
        self.lake = lake_for(settings["environment"])
        self.ops = OpsStore(settings.ops_path)
        self.warehouse = DuckDBWarehouse(settings)

    # -- helpers -----------------------------------------------------------
    def _task(self, run_id: int, name: str, batch_id: str | None, action: Callable):
        cfg, attempt = self.settings["pipeline"], 0
        while True:
            attempt += 1
            started, t0 = now(), time.perf_counter()
            try:
                result = action()
            except bronze.MissingColumnsError as exc:
                self.ops.log_task(run_id, name, batch_id, attempt, "REJECTED", started, time.perf_counter() - t0, str(exc))
                raise
            except Exception as exc:
                final = attempt >= cfg["max_attempts"]
                self.ops.log_task(run_id, name, batch_id, attempt, "FAILED" if final else "RETRY", started, time.perf_counter() - t0, repr(exc)[:500])
                if final:
                    raise
                log.warning("%s failed (attempt %d), retrying: %s", name, attempt, exc)
                time.sleep(cfg["backoff_seconds"] * 2 ** (attempt - 1))
            else:
                self.ops.log_task(run_id, name, batch_id, attempt, "SUCCESS", started, time.perf_counter() - t0)
                return result

    def pending_drops(self) -> list[str]:
        done = {(r["drop_date"], r["path"]) for r in self.ops.query("SELECT drop_date, path FROM files WHERE state IN ('GOLD','REJECTED','DUPLICATE_FILE')")}
        pending = []
        for folder in sorted(p for p in self.settings.landing_dir.glob("*") if p.is_dir()):
            if any((folder.name, f.name) not in done for f in self._files(folder)):
                pending.append(folder.name)
        return pending

    @staticmethod
    def _files(folder: Path) -> list[Path]:
        found = [f for f in folder.iterdir() if f.is_file() and f.stem.split("__")[0] in bronze.SOURCES]
        return sorted(found, key=lambda f: (bronze.SOURCES.index(f.stem.split("__")[0]), f.name))

    def _discover(self, drop: str) -> list[dict]:
        batches = []
        for path in self._files(self.settings.landing_dir / drop):
            batch_id = f"{path.stem}@{drop}"
            row = self.ops.file(batch_id)
            if row is None:
                digest = bronze.sha256(path)
                same = self.ops.query("SELECT batch_id FROM files WHERE sha256=? AND state<>'REJECTED'", (digest,))
                state, note = ("DUPLICATE_FILE", f"same content as {same[0]['batch_id']}") if same else ("DISCOVERED", None)
                self.ops.upsert("files", batch_id=batch_id, source=path.stem.split("__")[0], drop_date=drop, path=path.name, sha256=digest,
                                bytes=path.stat().st_size, state=state, updated_at=now(), note=note)
                row = self.ops.file(batch_id)
            if row["state"] in ("DISCOVERED", "BRONZE", "SILVER"):
                batches.append(row)
        return batches

    # -- stages ------------------------------------------------------------
    def _bronze(self, con, b: dict) -> int:
        self.faults.hit("bronze.before_write")
        path = self.settings.landing_dir / b["drop_date"] / b["path"]
        rows = bronze.ingest(con, self.lake, self.settings, path, b["source"], b["batch_id"], now())
        self.faults.hit("bronze.after_write")
        self.ops.update_file(b["batch_id"], state="BRONZE", rows_bronze=rows, rows_landed=_count_records(path))
        return rows

    def _silver(self, con, b: dict) -> tuple[int, int]:
        self.faults.hit("silver.before_write")
        bronze.batch_view(con, self.lake, self.settings, b["source"], b["batch_id"])
        silver.load_known_ids(con, self.lake, self.settings, b["source"], b["batch_id"])
        silver.validate(con, self.settings, b["source"], b["drop_date"])
        checks.assess_batch(con, self.ops, self.settings, b["source"], b["batch_id"], b["drop_date"])
        good, bad = silver.write_silver(con, self.lake, self.settings, b["source"], b["batch_id"], b["drop_date"])
        self.faults.hit("silver.after_write")
        self.ops.update_file(b["batch_id"], state="SILVER", rows_silver=good, rows_quarantined=bad)
        return good, bad

    def _gold(self, con, batch_ids: list[str]) -> None:
        gold.refresh(con, self.lake, self.settings, batch_ids, self.faults.hit)
        self.faults.hit("gold.after_commit")     # inside the task, so an error here is retried as well

    def _score(self, con) -> int:
        from finguard.ml import score
        return score.score_new(con, self.settings, on_step=self.faults.hit)

    def _marts(self, con) -> None:
        self.faults.hit("marts.before_write")
        con.execute("BEGIN")
        try:
            con.execute(sql("gold_marts"))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise

    def _reconcile(self, con, run_id: int) -> bool:
        counts = self.ops.query("""SELECT sum(rows_landed) landed, sum(rows_bronze) bronze, sum(rows_silver) silver, sum(rows_quarantined) bad
                                   FROM files WHERE source<>'customers' AND state NOT IN ('REJECTED','DUPLICATE_FILE')
                                   AND rows_silver IS NOT NULL""")[0]
        files = self.lake.files(self.settings.table_uri("silver", "transactions"))
        s_rows, s_amount, s_ids = con.execute(f"SELECT count(*), sum(amount), count(DISTINCT transaction_id) FROM {scan_sql(files)}").fetchall()[0]
        f_rows, f_amount, f_ids = con.execute("SELECT count(*), sum(amount), count(DISTINCT transaction_key) FROM fact_transactions").fetchall()[0]
        results = {
            "landed_equals_bronze": (counts["landed"], counts["bronze"]),
            "bronze_equals_silver_plus_quarantine": (counts["bronze"], (counts["silver"] or 0) + (counts["bad"] or 0)),
            "silver_log_equals_silver_table": (counts["silver"], s_rows),
            "silver_rows_equal_fact_rows": (s_rows, f_rows),
            "silver_amount_equals_fact_amount": (float(s_amount), float(f_amount)),
            "silver_ids_unique": (s_rows, s_ids),
            "fact_keys_unique": (f_rows, f_ids),
        }
        ok = True
        for name, (expected, actual) in results.items():
            passed = expected == actual
            ok &= passed
            self.ops.upsert("reconciliation", run_id=run_id, check_name=name, expected=expected, actual=actual, passed=int(passed))
        if not ok:
            raise RuntimeError(f"reconciliation failed: { {k: v for k, v in results.items() if v[0] != v[1]} }")
        return ok

    # -- run ---------------------------------------------------------------
    def run_drop(self, drop: str) -> dict:
        run_id, t0 = self.ops.start_run(drop), time.perf_counter()
        totals = {"files": 0, "records_ingested": 0, "records_silver": 0, "records_quarantined": 0}
        con = None
        try:
            batches = self._task(run_id, "discover", None, lambda: self._discover(drop))
            con = self._task(run_id, "connect", None, self.warehouse.connect)
            loaded = []
            for b in batches:
                try:
                    if b["state"] == "DISCOVERED":
                        totals["records_ingested"] += self._task(run_id, "bronze", b["batch_id"], lambda b=b: self._bronze(con, b))
                except bronze.MissingColumnsError as exc:
                    self.ops.update_file(b["batch_id"], state="REJECTED", note=str(exc))
                    self.ops.upsert("quality_alerts", batch_id=b["batch_id"], check_name="schema", source=b["source"], drop_date=drop,
                                    observed=0.0, threshold=1.0, message=str(exc))
                    continue
                if b["source"] != "customers" and b["state"] in ("DISCOVERED", "BRONZE"):
                    good, bad = self._task(run_id, "silver", b["batch_id"], lambda b=b: self._silver(con, b))
                    totals["records_silver"] += good
                    totals["records_quarantined"] += bad
                loaded.append(b["batch_id"])
                totals["files"] += 1
            if loaded:
                self._task(run_id, "gold", None, lambda: self._gold(con, loaded))
            alerts = self._task(run_id, "score", None, lambda: self._score(con))
            self._task(run_id, "marts", None, lambda: self._marts(con))
            for batch_id in loaded:
                self.ops.update_file(batch_id, state="GOLD")
            self._task(run_id, "reconcile", None, lambda: self._reconcile(con, run_id))
        except Exception as exc:
            self.ops.finish_run(run_id, "FAILED", time.perf_counter() - t0, error=repr(exc)[:500], **totals)
            raise
        finally:
            if con is not None:
                con.close()
        duration = time.perf_counter() - t0
        self.ops.finish_run(run_id, "SUCCESS", duration, alerts=alerts, **totals)
        log.info("drop %s: %s records, %s quarantined, %s alerts, %.1fs", drop, totals["records_ingested"], totals["records_quarantined"], alerts, duration)
        return {"run_id": run_id, "drop": drop, "duration_s": duration, "alerts": alerts, **totals}

    def run_pending(self, limit: int | None = None) -> list[dict]:
        return [self.run_drop(d) for d in self.pending_drops()[:limit]]


def _count_records(path: Path) -> int:
    """Independent record count, used to check that ingestion lost nothing."""
    with path.open("rb") as fh:
        lines = sum(1 for line in fh if line.strip())
    return lines if path.suffix == ".jsonl" else lines - 1
