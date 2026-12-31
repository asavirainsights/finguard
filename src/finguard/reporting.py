"""Builds docs/results.md from saved measurements. No number in that file is typed by hand."""
from __future__ import annotations

import json
import statistics
from datetime import UTC, datetime

from finguard.config import PROJECT_ROOT, Settings
from finguard.experiments.common import RESULTS, load
from finguard.ml.models import LABELS, MODEL_NAMES
from finguard.orchestration.ops import OpsStore
from finguard.storage.warehouse import DuckDBWarehouse

DOMAIN = {"finbank": "Generated bank", "paysim": "PaySim", "banksim": "BankSim"}


def table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def pct(v: float, digits: int = 1) -> str:
    return f"{100 * v:.{digits}f}%"


def ms(v: dict) -> str:
    return f"{v['mean']:.3f} ± {v['sd']:.3f}"


def collect(settings: Settings) -> dict:
    """Headline measurements, also saved as results/summary.json."""
    ops = OpsStore(settings.ops_path)
    with DuckDBWarehouse(settings).connect(read_only=True) as con:
        facts, value, fraud, alerts = con.execute("""SELECT count(*), sum(amount)::DOUBLE, count_if(is_fraud_label), count_if(s.risk_category='High')
            FROM fact_transactions LEFT JOIN transaction_scores s USING (transaction_key)""").fetchall()[0]
        live = con.execute("SELECT coalesce(sum(transactions),0)::BIGINT, coalesce(sum(labelled_fraud),0)::BIGINT, coalesce(sum(alerts),0)::BIGINT, coalesce(sum(true_alerts),0)::BIGINT FROM mart_daily WHERE data_split='live'").fetchall()[0]
    runs = ops.query("SELECT * FROM pipeline_runs WHERE status='SUCCESS'")
    files = ops.query("SELECT sum(rows_bronze) b, sum(rows_silver) s, sum(rows_quarantined) q, count(*) n FROM files WHERE source<>'customers'")[0]
    scores = {r["layer"]: r["s"] for r in ops.query("SELECT layer, sum(score*rows)/sum(rows) s FROM quality_scores WHERE source IN ('core_banking','card_gateway') GROUP BY layer")}
    checks = ops.query("SELECT sum(passed) p, count(*) n FROM reconciliation")[0]
    pointer = json.loads((settings.models_dir / "current.json").read_text())
    card = json.loads((settings.models_dir / pointer["card"]).read_text())
    seconds, records = sum(r["duration_s"] for r in runs), sum(r["records_ingested"] for r in runs)
    return {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "facts": facts, "value": value, "labelled_fraud": fraud, "alerts": alerts,
            "live": dict(zip(("transactions", "labelled_fraud", "alerts", "true_alerts"), live, strict=True)),
            "bronze": files["b"], "silver": files["s"], "quarantined": files["q"], "files": files["n"], "runs": len(runs), "run_seconds": seconds,
            "records_per_second": records / seconds, "ms_per_record": 1000 * seconds / records, "median_run_s": statistics.median(r["duration_s"] for r in runs),
            "quality": scores, "reconciliation": checks, "model": {k: card[k] for k in ("version", "selected_model", "registered_test", "registered_test_by_domain", "thresholds", "rows")}}


def _header(e: dict) -> str:
    return f"**Question.** {e['question']}\n\n**Method.** {e['method']}\n\n"


def _footer(e: dict, image: str | None) -> str:
    picture = f"\n\n![{e['experiment'].upper()} results](figures/{image}.png)" if image else ""
    return picture + "\n\n**Limitations.** " + " ".join(e["limitations"]) + "\n"


def _e1(e):
    r = e["results"]
    a = table(["Model", "Precision", "Recall", "F1", "ROC-AUC", "PR-AUC", "95% interval (first seed)", "Training"],
              [[LABELS[n], *(ms(r[n][m]) for m in ("precision", "recall", "f1", "roc_auc", "pr_auc")), "{:.3f} to {:.3f}".format(*r[n]["pr_auc_ci95_first_seed"]), f"{r[n]['fit_seconds']:.0f} s"] for n in MODEL_NAMES])
    b = table(["Model", *DOMAIN.values()], [[LABELS[n], *(f"{r[n]['by_domain'][d]['pr_auc']:.3f}" for d in DOMAIN)] for n in MODEL_NAMES])
    base = table(["", *DOMAIN.values()], [["Test transactions", *(f"{r['xgboost']['by_domain'][d]['rows']:,.0f}" for d in DOMAIN)], ["Labelled fraud", *(f"{r['xgboost']['by_domain'][d]['frauds']:,.0f}" for d in DOMAIN)],
                                          ["Base rate (PR-AUC of guessing)", *(f"{r['xgboost']['by_domain'][d]['base_rate']:.4f}" for d in DOMAIN)]])
    return f"Test set: {e['configuration']['test_rows']:,} transactions, {e['configuration']['test_frauds']:,} labelled fraud. Mean ± standard deviation over model seeds.\n\n{a}\n\nPR-AUC by source:\n\n{b}\n\n{base}"


def _e2(e):
    return table(["Training frauds kept", "Strategy", "PR-AUC", "F1, tuned threshold", "F1 at 0.5", "Precision at 0.5", "Recall at 0.5"],
                 [[f"{pct(t['frauds_kept'], 0)} ({t['train_frauds']:,})", t["strategy"].replace("_", " "), *(ms(t[k]) for k in ("pr_auc", "f1_tuned_threshold", "f1_at_0_5", "precision_at_0_5", "recall_at_0_5"))] for t in e["results"]["table"]])


def _e3(e):
    full = e["results"]["full_scale_last_drop"]
    rows = [[f"Small, {arm.replace('_', ' ')} (sum of {len(r['drops'])} drops)", f"{r['rebuild_total_s']:.1f} s", f"{r['incremental_total_s']:.1f} s", pct(1 - r["incremental_total_s"] / r["rebuild_total_s"]), "yes" if r["all_identical"] else "NO"]
            for arm, r in e["results"].items() if "drops" in r]
    rows.append([f"Full scale, last drop ({full['new_rows']:,} new of {full['total_rows']:,} rows)", f"{full['rebuild_s']:.1f} s", f"{full['incremental_s']:.1f} s", pct(1 - full["incremental_s"] / full["rebuild_s"]), "yes" if full["identical"] else "NO"])
    return table(["Workload", "Full rebuild", "Incremental", "Time saved", "Identical content"], rows)


def _e4(e):
    r = e["results"]
    rows = [[f"Idempotent, {k}", *(v[c] for c in ("trials", "faults_fired", "recovered", "trials_with_duplicates"))] for k, v in r["idempotent"].items()]
    rows.append(["Append-only control, crash", *(r["append_only_control"][c] for c in ("trials", "faults_fired", "recovered", "trials_with_duplicates"))])
    return table(["Arm", "Trials", "Faults that fired", "Exact recovery", "Trials with duplicates"], rows)


def _e5(e):
    r = e["results"]
    s = {(x["source"], x["layer"]): x["score"] for x in r["scores"]}
    a = table(["Source", "Bronze score", "Silver score"], [[src, f"{s[(src, 'bronze')]:.2f}", f"{s[(src, 'silver')]:.2f}"] for src in ("core_banking", "card_gateway", "paysim", "banksim")])
    b = table(["Measure", "Count"], [["Injected invalid records", f"{r['injected_invalid_records']:,}"], ["Caught by Silver rules", f"{r['invalid_records_caught']:,}"], ["Valid records wrongly rejected", r["valid_records_wrongly_rejected"]],
                                     ["Re-delivered copies", f"{r['redelivered_copies']:,}"], ["Copies removed", f"{r['copies_removed']:,}"]])
    return f"{a}\n\n{b}"


def _e6(e):
    r, order = e["results"], e["configuration"]["queries"]
    q = {(x["query"], x["layout"]): x for x in r["queries"]}
    layouts = ("as_loaded", "compacted", "z_ordered")
    a = table(["Query", *(f"{n.replace('_', '-')} (ms / MB read)" for n in layouts)], [[n.replace("_", " "), *(f"{q[(n, la)]['median_ms']:.1f} / {q[(n, la)]['bytes_read'] / 1e6:.1f}" for la in layouts)] for n in order])
    b = table(["Total", *(n.replace("_", "-") for n in layouts)], [["Query time", *(f"{r['total_ms'][n]:.0f} ms" for n in layouts)], ["Files", *(r["files"][n] for n in layouts)], ["Storage", *(f"{r['silver_bytes'][n] / 1e6:.1f} MB" for n in layouts)]])
    return f"{a}\n\n{b}\n\nLayout applied to the real table: **{r['applied_layout'].replace('_', '-')}**."


def _e7(e):
    r = e["results"]
    return table(["Fraud pattern", "Test transactions", "Recall, pattern in training", "Recall, pattern never seen", "Isolation Forest"],
                 [[n.replace("_", " "), v["test_transactions"], pct(v["recall_seen"]), pct(v["recall_unseen"]), pct(v["recall_isolation_forest"])] for n, v in r.items() if isinstance(v, dict)])


def _e8(e):
    return table(["Condition", "Highest feature PSI", "Features above 0.25", "PR-AUC, original model", "PR-AUC, retrained", "Precision", "Recall"],
                 [[t["condition"], f"{t['max_psi']:.2f}", f"{t['features_above_0_25']:.1f}", ms(t["pr_auc"]), ms(t["retrained_pr_auc"]), ms(t["precision"]), ms(t["recall"])] for t in e["results"]["table"]])


SECTIONS = {"e1": ("Fraud detection algorithms", _e1, "e1_algorithms"), "e2": ("Class imbalance", _e2, "e2_imbalance"), "e3": ("Batch and incremental processing", _e3, "e3_incremental"),
            "e4": ("Reliability under injected failures", _e4, "e4_reliability"), "e5": ("Data quality before and after", _e5, "e5_quality"), "e6": ("Query performance before and after", _e6, "e6_queries"),
            "e7": ("Fraud patterns the model never saw", _e7, "e7_changing_patterns"), "e8": ("Data drift", _e8, "e8_drift")}


def write_results(settings: Settings) -> str:
    s = collect(settings)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    t, live = s["model"]["registered_test"], s["live"]
    parts = ["# Results", "Generated by `python -m finguard report` from the files in `results/` and the pipeline's own logs. All transactions are simulated.", "## Summary",
             table(["Measure", "Value"], [
                 ["Transaction records ingested (Bronze)", f"{s['bronze']:,}"], ["Valid unique transactions (Silver and Gold)", f"{s['facts']:,}"], ["Quarantined records", f"{s['quarantined']:,}"],
                 ["Pipeline runs / source files", f"{s['runs']} / {s['files']}"], ["Reconciliation checks passed", f"{s['reconciliation']['p']} of {s['reconciliation']['n']}"],
                 ["Total pipeline time", f"{s['run_seconds']:.0f} s"], ["Average processing time per record", f"{s['ms_per_record']:.3f} ms ({s['records_per_second']:,.0f} records/s)"], ["Median run", f"{s['median_run_s']:.1f} s"],
                 ["Quality score, generated feeds", f"{s['quality']['bronze']:.2f} to {s['quality']['silver']:.2f} of 100"],
                 ["Registered model", LABELS[s["model"]["selected_model"]]], ["Test precision / recall / F1", f"{t['precision']:.3f} / {t['recall']:.3f} / {t['f1']:.3f}"], ["Test PR-AUC (guessing)", f"{t['pr_auc']:.3f} ({t['base_rate']:.4f})"],
                 ["Test frauds found", f"{t['tp']:,} of {t['frauds']:,}, with {t['fp']:,} false alerts"], ["Transactions flagged High, all periods", f"{s['alerts']:,}"],
                 ["Live drop", f"{live['transactions']:,} transactions, {live['true_alerts']} of {live['labelled_fraud']} frauds found, {live['alerts'] - live['true_alerts']} false alerts"]])]
    for name, (title, body, image) in SECTIONS.items():
        e = load(name)
        parts.append(f"## {name.upper()}: {title}")
        parts.append(_header(e) + body(e) + _footer(e, image) if e else "Not run yet.")
    out = PROJECT_ROOT / "docs" / "results.md"
    out.write_text("\n\n".join(parts) + "\n", encoding="utf-8", newline="\n")
    return str(out)
