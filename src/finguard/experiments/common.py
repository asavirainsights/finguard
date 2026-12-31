"""Shared helpers: workspaces, content fingerprints, result files and figures."""
from __future__ import annotations

import json
import platform
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import psutil

from finguard.config import PROJECT_ROOT, Settings, load_settings
from finguard.orchestration.runner import Pipeline
from finguard.storage.lake import scan_sql
from finguard.storage.warehouse import scratch

RESULTS, FIGURES = PROJECT_ROOT / "results", PROJECT_ROOT / "docs" / "figures"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#c2c2c2", "axes.labelcolor": MUTED, "text.color": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True, "axes.titleweight": "bold", "axes.titlesize": 11,
    "axes.titlelocation": "left", "legend.frameon": False, "figure.dpi": 130, "savefig.bbox": "tight"})


def workspace(root: Path, **overrides) -> Settings:
    base = {"storage": {"root": str(root)}, "public": {"paysim_percent": 0, "banksim_percent": 0}, "pipeline": {"backoff_seconds": 0.0}}
    for section, extra in overrides.items():
        base.setdefault(section, {}).update(extra)
    return load_settings(**base)


def fingerprint(settings: Settings) -> dict:
    """Order-independent content summary of Silver and Gold, ignoring load timestamps."""
    pipeline = Pipeline(settings)
    con = scratch(settings)
    files = pipeline.lake.files(settings.table_uri("silver", "transactions"))
    silver = con.execute(f"""SELECT count(*), sum(amount), md5(string_agg(transaction_id || amount || event_ts || status, ',' ORDER BY transaction_id))
                             FROM {scan_sql(files)}""").fetchall()
    con.close()
    with pipeline.warehouse.connect(read_only=True) as con:
        facts = con.execute("""SELECT count(*), sum(amount), md5(string_agg(concat_ws('|', transaction_key, customer_key, merchant_key, time_key,
            location_key, payment_method_key, amount, batch_id), ',' ORDER BY transaction_key)) FROM fact_transactions""").fetchall()
        dims = [con.execute(f"SELECT count(*), md5(string_agg(d::VARCHAR, ',' ORDER BY d::VARCHAR)) FROM {t} d").fetchall()
                for t in ("dim_customer", "dim_merchant", "dim_payment_method", "dim_location", "dim_time")]
    pipeline.ops.close()
    return {"silver": silver, "facts": facts, "dims": dims}


def save(name: str, question: str, method: str, config: dict, results: dict, limitations: list[str]) -> dict:
    RESULTS.mkdir(exist_ok=True)
    record = {"experiment": name, "question": question, "method": method, "configuration": config, "results": results,
              "limitations": limitations, "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
              "machine": {"logical_cpus": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
                          "os": platform.platform(), "python": platform.python_version()}}
    (RESULTS / f"{name}.json").write_text(json.dumps(record, indent=1, default=float), encoding="utf-8")
    return record


def load(name: str) -> dict | None:
    path = RESULTS / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def figure(fig, name: str) -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / f"{name}.png")
    plt.close(fig)


def barh(ax, labels, values, color=BLUE, fmt="{:.3f}", errors=None) -> None:
    y = range(len(labels))[::-1]
    ax.barh(list(y), values, height=0.6, color=color, xerr=errors, error_kw={"ecolor": INK, "elinewidth": 1})
    ax.set_yticks(list(y), labels)
    ax.grid(axis="y", visible=False)
    top = max(values) if len(values) else 1
    for yy, v, i in zip(y, values, range(len(values)), strict=True):
        offset = (errors[1][i] if errors is not None else 0) + top * 0.02
        ax.text(v + offset, yy, fmt.format(v), va="center", color=INK, fontsize=9)
    ax.set_xlim(0, top * 1.2)
