"""Experiments E1-E8. Each one writes results/<name>.json and a figure in docs/figures."""
from __future__ import annotations

import json
import logging
import os
import shutil
import statistics
import subprocess
import sys
import time

import numpy as np
from sklearn.metrics import average_precision_score

from finguard.config import PROJECT_ROOT, Settings
from finguard.experiments.common import (
    AQUA,
    BLUE,
    ORANGE,
    YELLOW,
    barh,
    figure,
    fingerprint,
    plt,
    save,
    workspace,
)
from finguard.ml.data import FEATURES, load_dataset, split_boundaries
from finguard.ml.evaluate import at_threshold, best_f1_threshold, evaluate
from finguard.ml.models import LABELS, MODEL_NAMES, FraudModel
from finguard.ml.score import load_current
from finguard.ml.train import compare
from finguard.orchestration.faults import POINTS, FaultInjector, SimulatedCrash, TransientError
from finguard.orchestration.runner import Pipeline
from finguard.quality.checks import psi
from finguard.sources.landing import DIRT_REJECT, bank_config, land_bank
from finguard.sources.synthetic import SCENARIOS, generate
from finguard.storage.lake import DeltaLakeStorage, scan_sql
from finguard.storage.warehouse import DuckDBWarehouse, scratch
from finguard.transform import gold

log = logging.getLogger("finguard.experiments")
METRICS = ("precision", "recall", "f1", "roc_auc", "pr_auc")


def _boundaries(settings: Settings, con) -> dict:
    """The registered model's time boundaries, so experiments and model card share one test set.
    The live drop came later and stays out of training, validation and test."""
    scorer = load_current(settings)
    return scorer.boundaries if scorer else split_boundaries(con, settings)


def _dataset(settings: Settings):
    with DuckDBWarehouse(settings).connect(read_only=True) as con:
        return load_dataset(con, settings, _boundaries(settings, con))


def _work(settings: Settings, name: str):
    path = settings.data_dir / "tmp" / name
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path


def e1_algorithms(settings: Settings, seeds=(42, 43, 44)) -> dict:
    """The same comparison as the registered training run, repeated with different model seeds."""
    data = _dataset(settings)
    runs = [compare(data, seed)[0] for seed in seeds]
    summary = {}
    for name in MODEL_NAMES:
        summary[name] = {m: {"mean": statistics.mean(r[name]["test"][m] for r in runs), "sd": statistics.stdev(r[name]["test"][m] for r in runs)} for m in METRICS}
        summary[name]["pr_auc_ci95_first_seed"] = runs[0][name]["test_pr_auc_ci"]
        summary[name]["pr_curve_first_seed"] = runs[0][name]["pr_curve"]
        summary[name]["fit_seconds"] = statistics.mean(r[name]["fit_seconds"] for r in runs)
        summary[name]["microseconds_per_transaction"] = statistics.mean(r[name]["microseconds_per_transaction"] for r in runs)
        summary[name]["confusion_first_seed"] = {k: runs[0][name]["test"][k] for k in ("tp", "fp", "fn", "tn")}
        summary[name]["by_domain"] = {d: {m: statistics.mean(r[name]["by_domain"][d][m] for r in runs) for m in (*METRICS, "frauds", "rows", "base_rate")}
                                      for d in runs[0][name]["by_domain"]}
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    names = list(MODEL_NAMES)
    pr = [summary[n]["pr_auc"]["mean"] for n in names]
    ci = [summary[n]["pr_auc_ci95_first_seed"] for n in names]
    barh(axes[0], [LABELS[n] for n in names], pr, errors=[[max(0, p - c[0]) for p, c in zip(pr, ci, strict=True)], [max(0, c[1] - p) for p, c in zip(pr, ci, strict=True)]])
    axes[0].set_title("Test PR-AUC (95% bootstrap interval)")
    for n, color in zip(("xgboost", "logistic_regression", "isolation_forest"), (BLUE, ORANGE, AQUA), strict=True):
        c = runs[0][n]["pr_curve"]
        axes[1].plot(c["recall"], c["precision"], color=color, lw=2, label=LABELS[n])
    axes[1].set(title="Precision-recall curves, test period", xlabel="Recall", ylabel="Precision", ylim=(0, 1.02))
    axes[1].legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3)
    figure(fig, "e1_algorithms")
    return save("e1", "Which algorithm detects fraud best on unseen, later transactions?",
                "Five models, identical features and chronological split per domain (60/20/20). F1 threshold chosen on validation, metrics on test. Three model seeds; bootstrap interval over test rows.",
                {"seeds": seeds, "test_rows": runs[0]["xgboost"]["test"]["rows"], "test_frauds": runs[0]["xgboost"]["test"]["frauds"]}, summary,
                ["Hyperparameters are sensible defaults, not tuned per model, so small gaps should not be over-interpreted.",
                 "All data is simulated. PaySim fraud empties the account, which makes amount-to-balance unrealistically strong.",
                 "Isolation Forest is unsupervised, so it solves a harder problem than the others."])


def e2_imbalance(settings: Settings, seeds=(1, 2, 3)) -> dict:
    data = _dataset(settings)
    train, val, test = (data.part(s) for s in ("train", "validation", "test"))
    del data
    out = []
    for kept in (1.0, 0.25, 0.05):
        for strategy in ("none", "class_weight", "undersample_10_to_1", "oversample_to_10pct"):
            for seed in seeds:
                rng = np.random.default_rng(seed)
                pos, neg = np.flatnonzero(train.y == 1), np.flatnonzero(train.y == 0)
                pos = rng.choice(pos, max(20, int(len(pos) * kept)), replace=False)
                neg = rng.choice(neg, min(len(neg), 150_000), replace=False)
                weight = None
                if strategy == "undersample_10_to_1":
                    neg = rng.choice(neg, min(len(neg), 10 * len(pos)), replace=False)
                elif strategy == "oversample_to_10pct":
                    pos = rng.choice(pos, len(neg) // 9)
                idx = np.concatenate([pos, neg])
                if strategy == "class_weight":
                    weight = np.where(train.y[idx] == 1, len(neg) / len(pos), 1.0).astype(np.float32)
                model = FraudModel("xgboost", seed).fit(train.X[idx], train.y[idx], weight)
                p_val, p = model.scores(val.X), model.scores(test.X)
                tuned, fixed = evaluate(test.y, p, best_f1_threshold(val.y, p_val)), at_threshold(test.y, p, 0.5)
                out.append({"frauds_kept": kept, "strategy": strategy, "seed": seed, "train_frauds": int(len(np.unique(pos))), "pr_auc": tuned["pr_auc"],
                            "f1_tuned_threshold": tuned["f1"], "recall_tuned": tuned["recall"], "precision_tuned": tuned["precision"],
                            "f1_at_0_5": fixed["f1"], "precision_at_0_5": fixed["precision"], "recall_at_0_5": fixed["recall"]})
    strategies, table = ("none", "class_weight", "undersample_10_to_1", "oversample_to_10pct"), []
    for kept in (1.0, 0.25, 0.05):
        for s in strategies:
            rows = [r for r in out if r["frauds_kept"] == kept and r["strategy"] == s]
            table.append({"frauds_kept": kept, "strategy": s, "train_frauds": rows[0]["train_frauds"],
                          **{k: {"mean": statistics.mean(r[k] for r in rows), "sd": statistics.stdev(r[k] for r in rows)}
                             for k in ("pr_auc", "f1_tuned_threshold", "f1_at_0_5", "precision_at_0_5", "recall_at_0_5")}})
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6), sharey=True)
    for ax, metric, title in zip(axes, ("f1_at_0_5", "f1_tuned_threshold"), ("F1 at the default 0.5 threshold", "F1 at a threshold tuned on validation"), strict=True):
        for i, (s, color) in enumerate(zip(strategies, (BLUE, ORANGE, AQUA, YELLOW), strict=True)):
            v = [next(t for t in table if t["frauds_kept"] == k and t["strategy"] == s)[metric] for k in (1.0, 0.25, 0.05)]
            ax.bar(np.arange(3) + (i - 1.5) * 0.2, [x["mean"] for x in v], 0.17, yerr=[x["sd"] for x in v], color=color, label=s.replace("_", " "), error_kw={"elinewidth": 1})
        ax.set_xticks(range(3), ["all frauds", "25%", "5%"])
        ax.set(title=title, xlabel="Training frauds kept")
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Test F1")
    axes[1].legend(loc="upper center", bbox_to_anchor=(-0.1, -0.2), ncol=4)
    figure(fig, "e2_imbalance")
    return save("e2", "How does class imbalance affect detection, and do resampling strategies help?",
                "XGBoost with four strategies while 100%, 25% and 5% of the training frauds are kept. Test data is never resampled.",
                {"seeds": seeds, "legitimate_training_rows": 150_000}, {"table": table, "runs": out},
                ["One model family.", "Legitimate training rows are capped at 150,000 without reweighting, so even the 'none' strategy trains on more fraud than occurs in reality. This is why its precision at 0.5 rises when frauds are removed."])


def _timed_pair(con, lake, ws, batches, repeats: int) -> dict:
    """Median times of an incremental refresh and a rebuild. The two alternate, so a change in machine load
    affects both. Repeating is valid because a refresh is idempotent."""
    times, rows = {"incremental": [], "rebuild": []}, {}
    for _ in range(repeats):
        for name, scope in (("incremental", batches), ("rebuild", None)):
            t0 = time.perf_counter()
            rows[name] = gold.refresh(con, lake, ws, scope)["rows"]
            times[name].append(time.perf_counter() - t0)
    return {"recomputed_rows": rows["incremental"], "total_rows": rows["rebuild"], "incremental_s": statistics.median(times["incremental"]),
            "rebuild_s": statistics.median(times["rebuild"]), "runs_s": times}


def e3_incremental(settings: Settings, drops: int = 9, repeats: int = 3) -> dict:
    """Gold refresh after each weekly drop, incremental against rebuild, small scale and full scale."""
    results = {}
    for arm, late in (("with_late_records", settings["synthetic"]["late_rate"]), ("no_late_records", 0.0)):
        root = _work(settings, f"e3_{arm}")
        ws = workspace(root, synthetic={"late_rate": late, "customers": 2500}, calendar={"weeks": drops})
        land_bank(ws)
        pipeline, rows = Pipeline(ws), []
        for drop in pipeline.pending_drops():
            pipeline.run_drop(drop)
            files = pipeline.ops.query("SELECT batch_id, rows_silver FROM files WHERE drop_date=?", (drop,))
            clean = fingerprint(ws)
            with pipeline.warehouse.connect() as con:
                timing = _timed_pair(con, pipeline.lake, ws, [f["batch_id"] for f in files], repeats)
            rows.append({"drop": drop, "new_rows": sum(f["rows_silver"] or 0 for f in files), **timing, "identical": fingerprint(ws) == clean})
        results[arm] = {"drops": rows, "incremental_total_s": sum(r["incremental_s"] for r in rows), "rebuild_total_s": sum(r["rebuild_s"] for r in rows),
                        "all_identical": all(r["identical"] for r in rows)}
        pipeline.ops.close()
        shutil.rmtree(root, ignore_errors=True)
    results["full_scale_last_drop"] = _full_scale(settings, repeats)
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.6), gridspec_kw={"width_ratios": [3, 2]})
    x, late_arm, on_time = range(1, drops + 1), results["with_late_records"]["drops"], results["no_late_records"]["drops"]
    axes[0].plot(x, [r["rebuild_s"] for r in late_arm], color=ORANGE, lw=2, marker="o", label="Full rebuild")
    axes[0].plot(x, [r["incremental_s"] for r in late_arm], color=BLUE, lw=2, marker="o", label="Incremental, 1% late records")
    axes[0].plot(x, [r["incremental_s"] for r in on_time], color=AQUA, lw=2, marker="o", label="Incremental, no late records")
    axes[0].set(title="Gold refresh after each drop, small workload", xlabel="Weekly drop", ylabel="Seconds (median of 3)", ylim=(0, None))
    axes[0].legend()
    full = results["full_scale_last_drop"]
    barh(axes[1], ["Full rebuild", "Incremental"], [full["rebuild_s"], full["incremental_s"]], fmt="{:.1f} s")
    axes[1].set_title(f"Last drop at full scale ({full['total_rows'] / 1e6:.2f}M rows)")
    figure(fig, "e3_incremental")
    return save("e3", "How much time does incremental Gold loading save, and is the result identical to a rebuild?",
                "After every weekly drop the Gold layer is refreshed incrementally and rebuilt from Silver, three times each in alternating order (median). Content hashes of facts and dimensions are compared. The last drop is also measured on a copy of the full warehouse.",
                {"drops": drops, "repeats": repeats, "customers": 2500, "sources": "synthetic bank only; full scale uses all sources"}, results,
                ["Measures the Gold stage only; Bronze and Silver are always incremental.", "The customer histories of all affected customers must still be read, so the saving is small for small tables.",
                 "The last full-scale drop contains only the generated bank's feeds, which favours incremental loading."])


def _full_scale(settings: Settings, repeats: int) -> dict:
    pipeline = Pipeline(settings)
    last = pipeline.ops.query("SELECT max(drop_date) d FROM files")[0]["d"]
    files = pipeline.ops.query("SELECT batch_id, rows_silver FROM files WHERE drop_date=?", (last,))
    warehouse = DuckDBWarehouse(settings)
    warehouse.path = _work(settings, "e3_full") / "copy.duckdb"
    shutil.copy(settings.warehouse_path, warehouse.path)
    summary = "SELECT count(*), sum(amount), bit_xor(hash(f)) FROM fact_transactions f"
    with warehouse.connect() as con:
        before = con.execute(summary).fetchall()
        batches = [f["batch_id"] for f in files]
        gold.refresh(con, pipeline.lake, settings, batches)
        middle = con.execute(summary).fetchall()
        timing = _timed_pair(con, pipeline.lake, settings, batches, repeats)
        identical = before == middle == con.execute(summary).fetchall()
    pipeline.ops.close()
    shutil.rmtree(warehouse.path.parent, ignore_errors=True)
    return {"drop": last, "new_rows": sum(f["rows_silver"] or 0 for f in files), **timing, "identical": identical}


class AppendOnlyStorage(DeltaLakeStorage):
    """Control arm for E4: the same pipeline without idempotent batch replacement."""

    def replace_batch(self, uri, table, batch_id):
        from deltalake import write_deltalake
        if not self.exists(uri):
            return super().replace_batch(uri, table, batch_id)
        write_deltalake(uri, table, mode="append", schema_mode="merge")


def e4_reliability(settings: Settings, trials: int = 45, seed: int = 7) -> dict:
    rng, root = np.random.default_rng(seed), _work(settings, "e4")
    options = {"synthetic": {"customers": 60, "dirty_rate": 0.03, "duplicate_rate": 0.02, "late_rate": 0.03}, "calendar": {"weeks": 2}, "engine": {"memory_limit": "500MB"}}
    template = workspace(root / "template", **options)
    land_bank(template)
    clean = workspace(root / "clean", **options)
    shutil.copytree(template.landing_dir, clean.landing_dir)
    Pipeline(clean).run_pending()
    expected = fingerprint(clean)
    points = [p for p in POINTS if p != "score.before_write"]
    rows = []
    for i in range(trials):
        # Every third trial kills a real process; the others raise inside this one.
        kind = ("transient", "crash", "kill")[i % 3]
        point, skip = points[(i // 3) % len(points)], int(rng.integers(0, 2))
        for arm in ("idempotent", "append_only") if kind == "crash" else ("idempotent",):
            ws = workspace(root / f"t{i}_{arm}", **options)
            shutil.copytree(template.landing_dir, ws.landing_dir)
            t0, interrupted, recovered, error = time.perf_counter(), False, False, None
            try:
                if kind == "kill":
                    code = (f"import json;from finguard.config import Settings;from finguard.orchestration.runner import Pipeline;"
                            f"from finguard.orchestration.faults import FaultInjector;Pipeline(Settings(json.loads({json.dumps(json.dumps(ws.values, default=str))})),"
                            f"FaultInjector('{point}','kill',skip={skip})).run_pending()")
                    exit_code = subprocess.run([sys.executable, "-c", code], capture_output=True, env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT / "src")}).returncode
                    interrupted = exit_code == 137
                else:
                    pipeline = _pipeline(ws, arm, FaultInjector(point, kind, skip=skip))
                    try:
                        pipeline.run_pending()
                        interrupted = pipeline.faults.fired > 0
                    except (SimulatedCrash, TransientError):
                        interrupted = True
                    pipeline.ops.close()
                pipeline = _pipeline(ws, arm)
                pipeline.run_pending()
                pipeline.ops.close()
                recovered = fingerprint(ws) == expected
            except Exception as exc:
                error = repr(exc)[:200]
            rows.append({"trial": i, "arm": arm, "kind": kind, "point": point, "fault_fired": interrupted, "recovered": recovered, "error": error,
                         "duplicates": _duplicates(ws), "seconds": time.perf_counter() - t0})
            shutil.rmtree(ws.data_dir, ignore_errors=True)
    shutil.rmtree(root, ignore_errors=True)

    def summary(arm, kind=None):
        sel = [r for r in rows if r["arm"] == arm and (kind is None or r["kind"] == kind)]
        return {"trials": len(sel), "faults_fired": sum(r["fault_fired"] for r in sel), "recovered": sum(r["recovered"] for r in sel),
                "trials_with_duplicates": sum(r["duplicates"] > 0 for r in sel)}
    results = {"idempotent": {k or "all": summary("idempotent", k) for k in (None, "transient", "crash", "kill")}, "append_only_control": summary("append_only"), "trials": rows}
    fig, ax = plt.subplots(figsize=(7.5, 2.6))
    bars = [("Idempotent: transient error", summary("idempotent", "transient")), ("Idempotent: crash", summary("idempotent", "crash")),
            ("Idempotent: process killed", summary("idempotent", "kill")), ("Append-only control: crash", summary("append_only"))]
    barh(ax, [b[0] for b in bars], [100 * b[1]["recovered"] / b[1]["trials"] for b in bars], fmt="{:.0f}%")
    ax.set(title="Trials ending in exactly the undisturbed state", xlabel="Percent of trials", xticks=range(0, 101, 20))
    figure(fig, "e4_reliability")
    return save("e4", "Does the pipeline recover from failures without losing or duplicating transactions?",
                "One fault per trial at a random pipeline point, then a normal restart. Recovery means Silver and Gold content hashes equal an undisturbed run. The control arm appends instead of replacing batches.",
                {"trials": trials, "seed": seed, "fault_points": points}, results,
                ["Faults are injected at chosen points between and inside stages; disk corruption, power loss and full disks were not tested.", "Small two-week workload.", "The control arm covers crashes only."])


def _pipeline(ws, arm, faults=None) -> Pipeline:
    p = Pipeline(ws, faults)
    if arm == "append_only":
        p.lake = AppendOnlyStorage()
    return p


def _duplicates(ws) -> int:
    lake, con, total = DeltaLakeStorage(), scratch(ws), 0
    for layer, table, key in (("bronze", "core_banking", "_batch_id || _row_number"), ("bronze", "card_gateway", "_batch_id || _row_number"), ("silver", "transactions", "transaction_id")):
        if files := lake.files(ws.table_uri(layer, table)):
            total += con.execute(f"SELECT count(*) - count(DISTINCT {key}) FROM {scan_sql(files)}").fetchall()[0][0]
    con.close()
    return total


def e5_quality(settings: Settings) -> dict:
    pipeline, con = Pipeline(settings), scratch(settings)
    ops = pipeline.ops
    scores = ops.query("""SELECT source, layer, sum(score*rows)/sum(rows) score, sum(rows) rows FROM quality_scores GROUP BY source, layer""")
    checks = ops.query("""SELECT q.layer, q.check_name, sum(q.pass_rate*s.rows)/sum(s.rows) pass_rate FROM quality_results q JOIN quality_scores s
                          USING(batch_id, layer) WHERE q.source IN ('core_banking','card_gateway') GROUP BY q.layer, q.check_name""")
    drops = {r["drop_date"] for r in ops.query("SELECT DISTINCT drop_date FROM files")}
    n = len(drops)
    truth = (settings.data_dir / "ground_truth" / "synthetic_truth.parquet").as_posix()
    q = scan_sql(pipeline.lake.files(settings.table_uri("silver", "quarantine")))
    reject = ", ".join(f"'{d}'" for d in DIRT_REJECT)
    con.execute(f"CREATE TEMP TABLE truth AS SELECT transaction_id, any_value(dirt) FILTER (dirt <> 'duplicate') dirt, count(*) copies FROM '{truth}' WHERE \"drop\" < {n} GROUP BY 1")
    con.execute(f"CREATE TEMP TABLE q AS SELECT transaction_id, rejection_reason, rejection_reason LIKE 'DUPLICATE%' AS dup FROM {q} WHERE source_system IN ('core_banking','card_gateway')")
    injected, caught = con.execute(f"SELECT count(*), count_if(transaction_id IN (SELECT transaction_id FROM q WHERE NOT dup)) FROM truth WHERE dirt IN ({reject})").fetchall()[0]
    wrong = con.execute(f"SELECT count(DISTINCT q.transaction_id) FROM q JOIN truth USING (transaction_id) WHERE NOT dup AND (dirt IS NULL OR dirt NOT IN ({reject}))").fetchall()[0][0]
    extra = con.execute(f"SELECT sum(copies - 1) FROM truth WHERE dirt IS NULL OR dirt NOT IN ({reject})").fetchall()[0][0]
    dup_caught = con.execute("SELECT count(*) FROM q WHERE dup").fetchall()[0][0]
    reasons = dict(con.execute("SELECT rejection_reason, count(*) FROM q GROUP BY 1 ORDER BY 2 DESC").fetchall())
    results = {"scores": scores, "checks_synthetic_sources": checks, "injected_invalid_records": injected, "invalid_records_caught": caught,
               "valid_records_wrongly_rejected": wrong, "redelivered_copies": int(extra or 0), "copies_removed": dup_caught, "quarantine_reasons": reasons}
    names = ["completeness", "validity", "uniqueness", "timeliness", "schema", "distribution"]
    rate = {(c["layer"], c["check_name"]): 100 * (1 - c["pass_rate"]) for c in checks}
    fig, ax = plt.subplots(figsize=(8, 3.4))
    for i, (layer, color, label) in enumerate((("bronze", ORANGE, "Bronze (as delivered)"), ("silver", BLUE, "Silver (after rules)"))):
        ax.bar(np.arange(6) + (i - 0.5) * 0.36, [rate[(layer, k)] for k in names], 0.33, color=color, label=label)
    ax.set_xticks(range(6), names)
    ax.set(title="Failure rate by quality dimension, synthetic sources (lower is better)", ylabel="Percent failing", ylim=(0, None))
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2)
    figure(fig, "e5_quality")
    return save("e5", "How much does data quality improve from Bronze to Silver, and are injected errors caught?",
                "Known errors are injected into the synthetic feeds and recorded in a ground-truth file the pipeline never reads. Scores are weighted by rows.",
                {"weights": settings["quality"]["weights"], "drops": n}, results,
                ["Error types were designed together with the rules, so perfect detection shows correct implementation, not detection of unknown error types.",
                 "Errors were injected into the synthetic sources only; the public datasets are already clean.", "Quarantined records are removed, not corrected, so part of the improvement is exclusion."])


def e6_queries(settings: Settings) -> dict:
    path = settings.data_dir / "performance" / "optimization.json"
    if not path.exists():
        raise RuntimeError("run `python -m finguard optimize` first")
    r = json.loads(path.read_text())
    names = list(dict.fromkeys(q["query"] for q in r["queries"]))
    value = {(q["query"], q["layout"]): q for q in r["queries"]}
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharey=True)
    for ax, field, scale, title in zip(axes, ("median_ms", "bytes_read"), (1, 1e6), ("Median query time (ms)", "Data read (MB)"), strict=True):
        for i, (layout, color) in enumerate((("as_loaded", ORANGE), ("compacted", AQUA), ("z_ordered", BLUE))):
            ax.barh(np.arange(len(names))[::-1] - (i - 1) * 0.27, [value[(n, layout)][field] / scale for n in names], 0.24, color=color, label=layout.replace("_", "-"))
        ax.set_yticks(np.arange(len(names))[::-1], [n.replace("_", " ") for n in names])
        ax.set_title(title)
        ax.grid(axis="y", visible=False)
    axes[0].legend(loc="upper center", bbox_to_anchor=(1, -0.08), ncol=3)
    figure(fig, "e6_queries")
    return save("e6", "Do compaction and Z-ordering make queries faster?",
                "The Silver table exactly as the pipeline left it, a compacted copy and a Z-ordered copy answer the same eight queries. Seven interleaved warm runs, median. Answers are checked for equality.",
                {"queries": names, "repeats": 7}, r,
                ["Warm operating-system file cache; cold-disk behaviour was not measured.", "About 1.7 million rows; benefits differ at other scales.",
                 "Compression changes from Snappy to ZSTD together with the layout, so the storage reduction combines both effects."])


def e7_changing_patterns(settings: Settings) -> dict:
    """Leave one fraud scenario out of training and validation, then test whether it is still caught."""
    truth = (settings.data_dir / "ground_truth" / "synthetic_truth.parquet").as_posix()
    with DuckDBWarehouse(settings).connect(read_only=True) as con:
        data = load_dataset(con, settings, _boundaries(settings, con))
        rows = con.execute(f"SELECT DISTINCT skey(transaction_id), scenario FROM '{truth}' WHERE scenario IS NOT NULL").fetchall()
    data = data.take(data.domain == "finbank")
    lookup = dict(rows)
    scenario = np.array([lookup.get(int(k), "") if y else "" for k, y in zip(data.key, data.y, strict=True)])
    results = {}

    def fit(exclude):
        keep = scenario != exclude if exclude else np.ones(len(data.y), bool)
        train, val = data.take(keep & (data.split == "train")), data.take(keep & (data.split == "validation"))
        model = FraudModel("xgboost", settings["ml"]["seed"]).fit(train.X, train.y, train.weight)
        return model, best_f1_threshold(val.y, model.scores(val.X))
    is_test = data.split == "test"
    full, cut = fit(None)
    anomaly = FraudModel("isolation_forest", settings["ml"]["seed"]).fit(data.X[data.split == "train"], None)
    legit = is_test & (data.y == 0)
    budget = float((full.scores(data.X[legit]) >= cut).mean())
    anomaly_cut = float(np.quantile(anomaly.scores(data.X[legit]), 1 - max(budget, 1e-4)))
    for s in SCENARIOS:
        target = is_test & (scenario == s)
        model, c = fit(s)
        results[s] = {"test_transactions": int(target.sum()), "recall_seen": float((full.scores(data.X[target]) >= cut).mean()),
                      "recall_unseen": float((model.scores(data.X[target]) >= c).mean()), "recall_isolation_forest": float((anomaly.scores(data.X[target]) >= anomaly_cut).mean())}
    results["false_positive_rate_of_full_model"] = budget
    fig, ax = plt.subplots(figsize=(9, 3.8))
    for i, (key, color, label) in enumerate((("recall_seen", BLUE, "Pattern present in training"), ("recall_unseen", ORANGE, "Pattern never seen"), ("recall_isolation_forest", AQUA, "Isolation Forest (no labels)"))):
        ax.bar(np.arange(7) + (i - 1) * 0.27, [results[s][key] for s in SCENARIOS], 0.24, color=color, label=label)
    ax.set_xticks(range(7), [s.replace("_", "\n") for s in SCENARIOS], fontsize=8)
    ax.set(title="Recall by fraud pattern, test period", ylabel="Recall", ylim=(0, 1.05))
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3)
    figure(fig, "e7_changing_patterns")
    return save("e7", "Can the model catch a fraud pattern it was never trained on?",
                "For each of the seven synthetic scenarios, XGBoost is trained without it and tested on it. Isolation Forest uses a threshold with the same false-positive rate as the full model on test data.",
                {"model": "xgboost", "domain": "synthetic bank"}, results,
                ["Scenarios are simulated and share building blocks, for example new devices.", "Some scenarios have few test transactions.", "The Isolation Forest threshold uses test-period legitimate rows, which favours it slightly."])


def _bank_features(root, seed: int, **drift):
    """Runs a small bank through the real pipeline and returns its features and labels."""
    ws = workspace(root, synthetic={"customers": 700, "seed": seed, "dirty_rate": 0.0, "duplicate_rate": 0.0, "late_rate": 0.0, "episodes_per_1000_customers_week": 3.0}, calendar={"weeks": 10})
    land_bank(ws, generate(bank_config(ws, **drift)))
    files = sorted(ws.landing_dir.iterdir())
    final = ws.landing_dir / files[-1].name
    pipeline = Pipeline(ws)
    # Merge the weekly files' processing into one Gold refresh: this experiment is about features, not loading.
    con = pipeline.warehouse.connect()
    from finguard.ingestion import bronze
    from finguard.transform import silver
    for folder in files:
        for path in Pipeline._files(folder):
            source, batch = path.stem, f"{path.stem}@{folder.name}"
            bronze.ingest(con, pipeline.lake, ws, path, source, batch, "")
            if source != "customers":
                bronze.batch_view(con, pipeline.lake, ws, source, batch)
                con.execute("CREATE OR REPLACE TEMP TABLE already_loaded(transaction_id VARCHAR)")
                silver.validate(con, ws, source, final.name)
                silver.write_silver(con, pipeline.lake, ws, source, batch, folder.name)
    gold.refresh(con, pipeline.lake, ws, None)
    cols = ", ".join(f"x.{f}" for f in FEATURES)
    data = con.execute(f"""SELECT {cols}, f.is_fraud_label::TINYINT y, epoch(f.event_ts)::BIGINT ts FROM fact_transactions f JOIN transaction_features x USING (transaction_key)
                           WHERE f.event_ts >= TIMESTAMP '{ws['calendar']['start']}' + INTERVAL 21 DAY ORDER BY f.event_ts, f.transaction_key""").df()
    con.close()
    pipeline.ops.close()
    shutil.rmtree(root, ignore_errors=True)
    return data[FEATURES].to_numpy(np.float32), data["y"].to_numpy(), data["ts"].to_numpy()


def feature_psi(reference: np.ndarray, current: np.ndarray, bins: int = 10) -> dict[str, float]:
    out = {}
    for j, name in enumerate(FEATURES):
        a, b = reference[:, j], current[:, j]
        edges = np.unique(np.nanquantile(a, np.linspace(0, 1, bins + 1)[1:-1])) if np.isfinite(a).any() else np.array([])
        count = [np.append(np.bincount(np.searchsorted(edges, v[np.isfinite(v)], side="right"), minlength=len(edges) + 1), np.isnan(v).sum()) for v in (a, b)]
        out[name] = psi(count[0].tolist(), count[1].tolist())
    return out


def plot_e8(table: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.8))
    x = np.arange(len(table))
    axes[0].bar(x - 0.18, [t["pr_auc"]["mean"] for t in table], 0.33, yerr=[t["pr_auc"]["sd"] for t in table], color=ORANGE, label="Original model", error_kw={"elinewidth": 1})
    axes[0].bar(x + 0.18, [t["retrained_pr_auc"]["mean"] for t in table], 0.33, yerr=[t["retrained_pr_auc"]["sd"] for t in table], color=BLUE, label="Retrained after drift", error_kw={"elinewidth": 1})
    axes[0].set(title="PR-AUC under data drift", ylim=(0, 1.05))
    axes[1].bar(x, [t["precision"]["mean"] for t in table], 0.5, yerr=[t["precision"]["sd"] for t in table], color=ORANGE, error_kw={"elinewidth": 1})
    axes[1].set(title="Precision of the original model at its fixed threshold", ylim=(0, 1.05))
    for ax in axes:
        ax.set_xticks(x, [t["condition"].replace(" + ", "\n+ ").replace("move ", "move\n").replace("amounts ", "amounts\n", 1) for t in table], fontsize=8)
        ax.grid(axis="x", visible=False)
    axes[0].legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    figure(fig, "e8_drift")


def e8_drift(settings: Settings, seeds=(100, 200, 300)) -> dict:
    conditions = {"no drift": {}, "amounts x1.5": {"amount_scale": 1.5}, "amounts x2.5": {"amount_scale": 2.5}, "30% move online": {"online_shift": 0.3},
                  "60% move online": {"online_shift": 0.6}, "amounts x2.5 + 60% online": {"amount_scale": 2.5, "online_shift": 0.6}}
    runs, root = [], _work(settings, "e8")
    for seed in seeds:
        X, y, ts = _bank_features(root / "base", seed)
        cut_ts = np.quantile(ts, 0.75)
        old, val = ts < cut_ts, ts >= cut_ts
        model = FraudModel("xgboost", seed).fit(X[old], y[old])
        cut = best_f1_threshold(y[val], model.scores(X[val]))
        for name, drift in conditions.items():
            Xn, yn, tn = _bank_features(root / "shifted", seed + 1, **drift)
            half = np.quantile(tn, 0.5)
            first, last = tn < half, tn >= half
            shift = feature_psi(X, Xn)
            top = max(shift, key=shift.get)
            stale = evaluate(yn[last], model.scores(Xn[last]), cut)
            fresh_model = FraudModel("xgboost", seed).fit(np.vstack([X, Xn[first]]), np.concatenate([y, yn[first]]))
            runs.append({"seed": seed, "condition": name, "max_psi": shift[top], "max_psi_feature": top, "features_above_0_25": sum(v > 0.25 for v in shift.values()),
                         "stale": {m: stale[m] for m in METRICS}, "retrained_pr_auc": float(average_precision_score(yn[last], fresh_model.scores(Xn[last])))})
    shutil.rmtree(root, ignore_errors=True)
    table = []
    for name in conditions:
        sel = [r for r in runs if r["condition"] == name]
        table.append({"condition": name, "max_psi": statistics.mean(r["max_psi"] for r in sel), "features_above_0_25": statistics.mean(r["features_above_0_25"] for r in sel),
                      **{m: {"mean": statistics.mean(r["stale"][m] for r in sel), "sd": statistics.stdev(r["stale"][m] for r in sel)} for m in METRICS},
                      "retrained_pr_auc": {"mean": statistics.mean(r["retrained_pr_auc"] for r in sel), "sd": statistics.stdev(r["retrained_pr_auc"] for r in sel)}})
    plot_e8(table)
    return save("e8", "What happens to detection when legitimate customer behaviour drifts, and does retraining help?",
                "A model trained on one simulated bank is applied to a second bank whose legitimate purchases cost more or move online. PSI compares feature distributions. Retraining adds the first half of the shifted period.",
                {"seeds": seeds, "customers": 700, "weeks": 10, "conditions": conditions}, {"table": table, "runs": runs},
                ["Only legitimate behaviour drifts; fraud amounts stay the same.", "Small simulated banks, so the variation between seeds is large.", "Retraining assumes that labels for the shifted period are already available.", "Retraining also adds data. It helps by a similar amount without drift, so most of its gain is not adaptation to drift."])


EXPERIMENTS = {"e1": e1_algorithms, "e2": e2_imbalance, "e3": e3_incremental, "e4": e4_reliability, "e5": e5_quality, "e6": e6_queries, "e7": e7_changing_patterns, "e8": e8_drift}


def run_experiments(settings: Settings, names: list[str]) -> None:
    for name in names or EXPERIMENTS:
        t0 = time.perf_counter()
        EXPERIMENTS[name](settings)
        log.info("%s finished in %.0fs", name, time.perf_counter() - t0)
