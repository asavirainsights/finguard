"""Small self-contained demonstration: the committed sample files, processed in their own folder.

The sample holds generated data only. PaySim and BankSim have their own licences and are not redistributed.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from finguard.config import PROJECT_ROOT, Settings, load_settings

SAMPLE = PROJECT_ROOT / "data" / "sample"
DROPS = 6


def demo_settings(root: Path | str = "data/demo") -> Settings:
    return load_settings(storage={"root": str(root)}, calendar={"weeks": DROPS}, public={"paysim_percent": 0, "banksim_percent": 0},
                         synthetic={"customers": 250, "episodes_per_1000_customers_week": 9.0})


def write_sample() -> dict:
    """Recreates data/sample from the configured seed."""
    from finguard.sources.landing import land_bank
    settings = demo_settings("data/tmp/sample")
    shutil.rmtree(settings.data_dir, ignore_errors=True)
    counts = land_bank(settings)
    for drop in settings.landing_dir.iterdir():
        shutil.copytree(drop, SAMPLE / drop.name, dirs_exist_ok=True)
    shutil.rmtree(settings.data_dir)
    return counts


def run_demo(root: Path | str = "data/demo") -> dict:
    """Load all drops but one, train, then score the last drop as unseen data. Safe to repeat."""
    from finguard.ml.score import current_path
    from finguard.ml.train import train_and_register
    from finguard.orchestration.runner import Pipeline
    from finguard.performance.optimize import optimize_lake
    settings = demo_settings(root)
    for drop in sorted(p for p in SAMPLE.iterdir() if p.is_dir()):
        shutil.copytree(drop, settings.landing_dir / drop.name, dirs_exist_ok=True)
    if not current_path(settings).exists():
        Pipeline(settings).run_pending(max(0, len(Pipeline(settings).pending_drops()) - 1))
        train_and_register(settings)
        optimize_lake(settings)
    Pipeline(settings).run_pending()
    with Pipeline(settings).warehouse.connect(read_only=True) as con:
        facts, alerts = con.execute("SELECT (SELECT count(*) FROM fact_transactions), (SELECT count(*) FROM fact_fraud_alerts)").fetchall()[0]
    return {"folder": str(settings.data_dir), "transactions": facts, "alerts": alerts}
