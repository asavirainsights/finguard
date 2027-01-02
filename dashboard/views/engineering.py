import data
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import ui

ui.page("Data engineering", "Medallion layers, pipeline runs and data quality")
files = data.ops("SELECT * FROM files")
tx = files[files.source != "customers"]
gold = int(data.warehouse("SELECT count(*) n FROM fact_transactions").n[0])
runs = data.ops("SELECT * FROM pipeline_runs ORDER BY run_id")
retries = data.ops("SELECT count(*) n FROM task_runs WHERE status='RETRY'").n[0]
done = runs[runs.status == "SUCCESS"]
bronze, silver, bad = int(tx.rows_bronze.sum()), int(tx.rows_silver.sum()), int(tx.rows_quarantined.sum())
ui.tiles([("Bronze records", f"{bronze:,}", "Raw transactions exactly as delivered"), ("Silver records", f"{silver:,}", "Typed, validated, unique"), ("Gold facts", f"{gold:,}", "Rows in fact_transactions"),
          ("Quarantined records", f"{bad:,}", f"{ui.pct(bad / max(1, bronze), 2)} of Bronze, kept with a reason"), ("Pipeline runs", f"{len(runs)}", f"{len(done)} succeeded, {int(retries)} task retries"),
          ("Median run time", f"{done.duration_s.median():.1f} s", f"Longest {done.duration_s.max():.1f} s"),
          ("Throughput", f"{done.records_ingested.sum() / done.duration_s.sum():,.0f} / s", "Records per second, landing to Gold"), ("Files processed", f"{int((files.state == 'GOLD').sum())}", f"{int((files.state != 'GOLD').sum())} rejected or duplicate")])

stage = data.ops("""SELECT r.run_id, r.drop_date, t.task, sum(t.duration_s) s FROM task_runs t JOIN pipeline_runs r USING(run_id) WHERE t.status='SUCCESS' AND t.task IN ('bronze','silver','gold','score','marts') GROUP BY 1,2,3""")
fig = go.Figure()
for name, color in zip(("bronze", "silver", "gold", "score", "marts"), (ui.AMBER, ui.CYAN, ui.VIOLET, ui.PINK, ui.GREEN), strict=True):
    d = stage[stage.task == name]
    fig.add_bar(x=d.run_id, y=d.s, name=ui.nice(name), marker={"color": color, "line": {"color": ui.CARD, "width": 1}}, customdata=d.drop_date, hovertemplate="Run %{x}, drop %{customdata}<br>%{y:.1f} s<extra>" + ui.nice(name) + "</extra>")
fig.update_layout(barmode="stack")
fig.update_xaxes(title="Pipeline run")
fig.update_yaxes(title="Seconds")
ui.show(fig, "Processing time per run and stage")

left, right = st.columns(2)
scores = data.ops("SELECT drop_date, layer, sum(score*rows)/sum(rows) s FROM quality_scores WHERE source IN ('core_banking','card_gateway') GROUP BY 1,2 ORDER BY 1")
with left:
    fig = go.Figure()
    for layer, color, label in (("bronze", ui.AMBER, "Bronze, as delivered"), ("silver", ui.CYAN, "Silver, after rules")):
        d = scores[scores.layer == layer]
        fig.add_scatter(x=pd.to_datetime(d.drop_date), y=d.s, name=label, mode="lines+markers", line={"color": color, "width": 2}, marker={"size": 7}, hovertemplate="%{x|%d %b}: %{y:.2f}<extra></extra>")
    fig.add_hline(y=data.SETTINGS["quality"]["min_score"], line={"color": ui.RED, "dash": "dash", "width": 1}, annotation_text="Alert threshold", annotation_position="bottom right")
    ui.show(fig, "Data quality score, generated bank feeds")
with right:
    reasons = pd.DataFrame(data.ops("SELECT check_name, avg(pass_rate) p FROM quality_results WHERE layer='bronze' GROUP BY 1 ORDER BY 2"))
    ui.show(ui.hbar([ui.nice(n) for n in reasons.check_name], reasons.p, ui.CYAN, [ui.pct(v, 2) for v in reasons.p], "%{y}: %{x:.2%}<extra></extra>").update_xaxes(tickformat=".0%", range=[0, 1.18]), "Average Bronze pass rate by check")

alerts = data.ops("SELECT drop_date AS 'Drop', source AS 'Source', message AS 'Alert' FROM quality_alerts ORDER BY drop_date DESC")
st.subheader("Quality alerts")
if len(alerts):
    st.dataframe(alerts, hide_index=True, width="stretch")
else:
    st.markdown("No checks are below their threshold.")
st.subheader("Reconciliation of the latest run")
recon = data.ops("SELECT check_name, expected, actual, passed FROM reconciliation WHERE run_id=(SELECT max(run_id) FROM reconciliation)")
st.dataframe(pd.DataFrame({"Check": recon.check_name.map(ui.nice), "Expected": recon.expected, "Actual": recon.actual, "Result": recon.passed.map({1: "Passed", 0: "Failed"})}), hide_index=True, width="stretch",
             column_config={c: st.column_config.NumberColumn(format="localized") for c in ("Expected", "Actual")})
st.subheader("Execution history")
st.dataframe(runs.sort_values("run_id", ascending=False)[["run_id", "drop_date", "status", "started_at", "duration_s", "files", "records_ingested", "records_quarantined", "alerts"]], hide_index=True, width="stretch", height=300,
             column_config={"run_id": "Run", "drop_date": "Drop", "status": "Status", "started_at": "Started (UTC)", "duration_s": st.column_config.NumberColumn("Seconds", format="%.1f"), "files": "Files",
                            "records_ingested": st.column_config.NumberColumn("Ingested", format="localized"), "records_quarantined": "Quarantined", "alerts": "New alerts"})
