"""Operational metadata in SQLite: runs, tasks, file state, quality, reconciliation.

SQLite is separate from the warehouse so the dashboard can read run history while a
pipeline run holds the DuckDB write lock.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS pipeline_runs(
  run_id INTEGER PRIMARY KEY, drop_date TEXT, status TEXT, started_at TEXT, finished_at TEXT,
  duration_s REAL, files INTEGER DEFAULT 0, records_ingested INTEGER DEFAULT 0,
  records_silver INTEGER DEFAULT 0, records_quarantined INTEGER DEFAULT 0, alerts INTEGER DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS task_runs(
  id INTEGER PRIMARY KEY, run_id INTEGER, task TEXT, batch_id TEXT, attempt INTEGER, status TEXT,
  started_at TEXT, duration_s REAL, error TEXT);
CREATE TABLE IF NOT EXISTS files(
  batch_id TEXT PRIMARY KEY, source TEXT, drop_date TEXT, path TEXT, sha256 TEXT, bytes INTEGER,
  state TEXT, rows_landed INTEGER, rows_bronze INTEGER, rows_silver INTEGER, rows_quarantined INTEGER,
  updated_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS quality_results(
  batch_id TEXT, layer TEXT, source TEXT, drop_date TEXT, check_name TEXT, pass_rate REAL, detail TEXT,
  PRIMARY KEY(batch_id, layer, check_name));
CREATE TABLE IF NOT EXISTS quality_scores(
  batch_id TEXT, layer TEXT, source TEXT, drop_date TEXT, rows INTEGER, score REAL, PRIMARY KEY(batch_id, layer));
CREATE TABLE IF NOT EXISTS quality_alerts(
  batch_id TEXT, check_name TEXT, source TEXT, drop_date TEXT, observed REAL, threshold REAL, message TEXT,
  PRIMARY KEY(batch_id, check_name));
CREATE TABLE IF NOT EXISTS reconciliation(
  run_id INTEGER, check_name TEXT, expected REAL, actual REAL, passed INTEGER, PRIMARY KEY(run_id, check_name));
CREATE TABLE IF NOT EXISTS schema_registry(source TEXT PRIMARY KEY, columns TEXT, version INTEGER, updated_at TEXT);
CREATE TABLE IF NOT EXISTS distribution_reference(source TEXT PRIMARY KEY, histogram TEXT, batch_id TEXT);
CREATE TABLE IF NOT EXISTS query_log(
  id INTEGER PRIMARY KEY, query_name TEXT, layout TEXT, duration_ms REAL, rows INTEGER, recorded_at TEXT);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class OpsStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA synchronous=NORMAL")
        self.con.executescript(SCHEMA)

    def close(self) -> None:
        self.con.close()

    def query(self, statement: str, params: tuple = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.con.execute(statement, params)]

    def upsert(self, table: str, **row: Any) -> None:
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        self.con.execute(f"INSERT OR REPLACE INTO {table}({cols}) VALUES({marks})", tuple(row.values()))

    # runs -----------------------------------------------------------------
    def start_run(self, drop_date: str) -> int:
        # A run still marked RUNNING belongs to a process that died; record that honestly.
        self.con.execute("UPDATE pipeline_runs SET status='ABANDONED', finished_at=? WHERE status='RUNNING'", (now(),))
        cur = self.con.execute(
            "INSERT INTO pipeline_runs(drop_date, status, started_at) VALUES(?, 'RUNNING', ?)", (drop_date, now()))
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, duration: float, **fields: Any) -> None:
        fields = {"status": status, "finished_at": now(), "duration_s": duration, **fields}
        sets = ", ".join(f"{k}=?" for k in fields)
        self.con.execute(f"UPDATE pipeline_runs SET {sets} WHERE run_id=?", (*fields.values(), run_id))

    def log_task(self, run_id: int, task: str, batch_id: str | None, attempt: int, status: str,
                 started_at: str, duration: float, error: str | None = None) -> None:
        self.con.execute(
            "INSERT INTO task_runs(run_id,task,batch_id,attempt,status,started_at,duration_s,error) VALUES(?,?,?,?,?,?,?,?)",
            (run_id, task, batch_id, attempt, status, started_at, duration, error))

    # files ----------------------------------------------------------------
    def file(self, batch_id: str) -> dict[str, Any] | None:
        rows = self.query("SELECT * FROM files WHERE batch_id=?", (batch_id,))
        return rows[0] if rows else None

    def update_file(self, batch_id: str, **fields: Any) -> None:
        fields["updated_at"] = now()
        sets = ", ".join(f"{k}=?" for k in fields)
        self.con.execute(f"UPDATE files SET {sets} WHERE batch_id=?", (*fields.values(), batch_id))

    def get_json(self, table: str, source: str, column: str) -> Any | None:
        rows = self.query(f"SELECT {column} AS v FROM {table} WHERE source=?", (source,))
        return json.loads(rows[0]["v"]) if rows else None
