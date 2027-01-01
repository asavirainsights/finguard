"""Command line entry point: python -m finguard <command>"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from finguard.config import PROJECT_ROOT, load_settings
from finguard.logging_setup import configure_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="finguard", description="Banking fraud detection and data engineering platform")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("land", help="create landing files from the synthetic bank and the public datasets")
    run = sub.add_parser("run", help="process pending drops (safe to repeat)")
    run.add_argument("--drops", type=int, help="process at most this many drops")
    sub.add_parser("rebuild", help="rebuild Gold from Silver")
    sub.add_parser("train", help="train and compare models, register the best, score history")
    sub.add_parser("optimize", help="measure, compact the lake, measure again")
    exp = sub.add_parser("experiment", help="run controlled experiments")
    exp.add_argument("names", nargs="*", help="e1 ... e8 (default: all)")
    sub.add_parser("report", help="write docs/results.md from saved measurements")
    sub.add_parser("status", help="show pipeline state")
    sub.add_parser("inventory", help="print file counts and sizes of the lake tables as JSON")
    exp = sub.add_parser("export", help="write Gold as Parquet files for a cloud warehouse")
    exp.add_argument("target", nargs="?", default=None, help="folder (default: data/export)")
    sub.add_parser("sample", help="recreate the small sample dataset in data/sample")
    sub.add_parser("demo", help="process the sample dataset in data/demo, without any download")
    dash = sub.add_parser("dashboard", help="start the Streamlit dashboard")
    dash.add_argument("--demo", action="store_true", help="show the demo data instead of the full data")
    args = parser.parse_args(argv)
    settings = load_settings()
    configure_logging(settings.data_dir / "logs")

    if args.command == "land":
        from finguard.sources.landing import land_bank, land_public
        print(json.dumps({**land_bank(settings), **land_public(settings)}))
    elif args.command in ("run", "rebuild", "status"):
        from finguard.orchestration.runner import Pipeline
        pipeline = Pipeline(settings)
        if args.command == "run":
            print(json.dumps(pipeline.run_pending(args.drops), indent=1))
        elif args.command == "rebuild":
            from finguard.transform import gold
            with pipeline.warehouse.connect() as con:
                print(gold.refresh(con, pipeline.lake, settings, None))
                pipeline._score(con)
                pipeline._marts(con)
        else:
            print("pending drops:", pipeline.pending_drops())
            for row in pipeline.ops.query("SELECT run_id, drop_date, status, round(duration_s,1) s, records_ingested, records_quarantined, alerts FROM pipeline_runs ORDER BY run_id"):
                print(row)
    elif args.command == "train":
        from finguard.ml.train import train_and_register
        train_and_register(settings)
    elif args.command == "optimize":
        from finguard.performance.optimize import optimize_lake
        print(json.dumps(optimize_lake(settings), indent=1))
    elif args.command == "inventory":
        from finguard.performance.optimize import lake_inventory
        print(json.dumps(lake_inventory(settings)))
    elif args.command == "experiment":
        from finguard.experiments.suite import run_experiments
        run_experiments(settings, args.names)
    elif args.command == "report":
        from finguard.reporting import write_results
        print(write_results(settings))
    elif args.command == "export":
        from finguard.storage.export import export_gold
        print(json.dumps(export_gold(settings, args.target), indent=1))
    elif args.command == "sample":
        from finguard.demo import write_sample
        print(json.dumps(write_sample()))
    elif args.command == "demo":
        from finguard.demo import run_demo
        print(json.dumps(run_demo(), indent=1))
    elif args.command == "dashboard":
        env = {**os.environ, **({"FINGUARD__STORAGE__ROOT": "data/demo"} if args.demo else {})}
        return subprocess.call([sys.executable, "-m", "streamlit", "run", str(PROJECT_ROOT / "dashboard" / "app.py")], cwd=PROJECT_ROOT, env=env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
