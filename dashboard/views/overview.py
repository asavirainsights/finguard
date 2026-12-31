import data
import plotly.graph_objects as go
import streamlit as st
import ui

ui.page("Executive overview", "Simulated banking activity across four source systems")
total = data.warehouse("SELECT sum(transactions) n, sum(amount) amount, sum(alerts) alerts, sum(labelled_fraud) fraud FROM mart_daily").iloc[0]
held = data.warehouse("""SELECT coalesce(sum(true_alerts),0) tp, coalesce(sum(alerts),0) alerts, coalesce(sum(labelled_fraud),0) fraud, min(date) a, max(date) b
                         FROM mart_daily WHERE data_split IN ('test','live')""").iloc[0]
runs = data.ops("SELECT status, count(*) n FROM pipeline_runs GROUP BY status").set_index("status")["n"]
last = data.ops("SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1").iloc[0]
quality = data.ops("SELECT sum(score*rows)/sum(rows) s FROM quality_scores WHERE layer='silver'").iloc[0]["s"]
recon = data.ops("SELECT avg(passed) p, count(*) n FROM reconciliation").iloc[0]
recall = held.tp / held.fraud if held.fraud else None
precision = held.tp / held.alerts if held.alerts else None

ui.tiles([
    ("Transactions", f"{int(total.n):,}", "Loaded, validated and de-duplicated"),
    ("Transaction value", ui.money(float(total.amount)), "Sum over simulated currencies"),
    ("Suspicious transactions", f"{int(total.alerts):,}", "Scored High risk by the model"),
    ("Confirmed fraud cases", f"{int(total.fraud):,}", "Labels from the simulators, not predictions"),
    ("Fraud detection rate", ui.pct(recall), "Recall on periods the model never saw"),
    ("Alert precision", ui.pct(precision), "Share of those alerts that are labelled fraud"),
    ("Pipeline health", str(last.status).capitalize(), f"{int(runs.get('SUCCESS', 0))} of {int(runs.sum())} runs succeeded, {ui.pct(recon.p, 0)} of {int(recon.n)} reconciliation checks passed"),
    ("Silver quality score", f"{quality:.1f} / 100", "Weighted by records"),
])

weekly = data.warehouse("""SELECT date_trunc('week', date)::DATE AS week, source_system, sum(transactions) n FROM mart_daily GROUP BY ALL ORDER BY 1""")
fig = go.Figure()
for source, label in data.SOURCES.items():
    d = weekly[weekly.source_system == source]
    fig.add_bar(x=d.week, y=d.n, name=label, marker={"color": ui.SOURCE_COLOR[source], "line": {"color": "#fff", "width": 1}},
                hovertemplate="%{x|%d %b %Y}<br>%{y:,} transactions<extra>" + label + "</extra>")
fig.update_layout(barmode="stack")
left, right = st.columns([3, 2])
with left:
    ui.show(fig, "Transactions per week")
risk = data.warehouse("SELECT risk_category, sum(transactions) n, sum(labelled_fraud) f FROM mart_risk_distribution GROUP BY 1").set_index("risk_category")
with right:
    names = [r for r in ("High", "Medium", "Low") if r in risk.index]
    rate = [float(risk.f[r] / risk.n[r]) for r in names]
    ui.show(ui.hbar([f"{r} ({int(risk.n[r]):,})" for r in names], rate, [ui.RISK[r] for r in names], [ui.pct(v, 2) for v in rate], "%{y}: %{x:.2%}<extra></extra>").update_xaxes(tickformat=".0%", range=[0, 1.15]),
            "Labelled fraud share in each risk category")
st.caption("PaySim covers 30 simulated days, so weekly volume rises in June. Fraud labels come from the simulators; the detection rate compares model alerts with those labels.")
