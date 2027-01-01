import datetime as dt

import data
import plotly.graph_objects as go
import streamlit as st
import ui

ui.page("Executive overview", "Detection results, model quality and pipeline health on simulated data")
PERIODS = {"30 days": 30, "90 days": 90, "All": None}
note, choice = st.columns([3, 1.25], vertical_alignment="center")
period = choice.segmented_control("Period", list(PERIODS), default="All", label_visibility="collapsed") or "All"
newest = data.warehouse("SELECT max(date) d FROM mart_daily").d[0].date()
since = newest - dt.timedelta(days=PERIODS[period] - 1) if PERIODS[period] else dt.date(1900, 1, 1)
note.caption(f"Newest data: {newest:%d %B %Y}. The period applies to everything on this page except quality, pipeline and model results.")

total = data.warehouse("SELECT sum(transactions) n, sum(amount) amount, sum(alerts) alerts, sum(labelled_fraud) fraud FROM mart_daily WHERE date >= ?", (since,)).iloc[0]
held = data.warehouse("""SELECT coalesce(sum(true_alerts),0) tp, coalesce(sum(alerts),0) alerts, coalesce(sum(labelled_fraud),0) fraud
                         FROM mart_daily WHERE data_split IN ('test','live') AND date >= ?""", (since,)).iloc[0]
runs = data.ops("SELECT status, count(*) n FROM pipeline_runs GROUP BY status").set_index("status")["n"]
quality = data.ops("SELECT sum(score*rows)/sum(rows) s FROM quality_scores WHERE layer='silver'").iloc[0]["s"]
recon = data.ops("SELECT sum(passed) p, count(*) n FROM reconciliation").iloc[0]
recall = held.tp / held.fraud if held.fraud else None
precision = held.tp / held.alerts if held.alerts else None
ui.tiles([
    ("Suspicious transactions", f"{int(total.alerts):,}", "Scored High risk by the model"),
    ("Confirmed fraud cases", f"{int(total.fraud):,}", "Labels from the simulators, not predictions"),
    ("Fraud detection rate", ui.pct(recall), "Labelled fraud found in periods the model never saw"),
    ("Transactions", f"{int(total.n):,}", f"Total value {ui.money(float(total.amount))} in mixed simulated currencies"),
    ("Pipeline health", f"{int(runs.get('SUCCESS', 0))} / {int(runs.sum())}", f"Runs succeeded; {int(recon.p)} of {int(recon.n)} checks passed"),
], highlight="Suspicious transactions")

left, right = st.columns([2.1, 1])
with left:
    step = "week" if period == "All" else "day"
    line = data.warehouse(f"SELECT date_trunc('{step}', date)::DATE AS t, sum(labelled_fraud) fraud, sum(alerts) alerts FROM mart_daily WHERE date >= ? GROUP BY 1 ORDER BY 1", (since,))
    fig = go.Figure()
    ui.area(fig, line.t, line.fraud, "Labelled fraud", ui.RED)
    ui.area(fig, line.t, line.alerts, "Model alerts", ui.AMBER)
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(rangemode="tozero")
    fig.update_xaxes(showgrid=False)
    ui.show(fig, f"Detection timeline, per {step}", height=404)
with right:
    places = data.warehouse("""SELECT l.country, any_value(l.city) AS example, count(*) n, count_if(f.is_fraud_label) fraud FROM fact_transactions f JOIN dim_location l USING (location_key)
                               WHERE l.country IS NOT NULL AND f.event_ts >= ? GROUP BY 1 HAVING count(*) >= 200 ORDER BY count_if(f.is_fraud_label) / count(*) DESC, 1 LIMIT 4""", (since,))
    body = "".join(ui.row(data.COUNTRIES.get(p.country, p.country), f"{int(p.fraud):,} fraud cases in {int(p.n):,}", ui.pct(p.fraud / p.n, 2), ui.RED if i < 2 else ui.AMBER,
                          f'<span class="fg-code">{p.country}</span>', i < 2) for i, p in enumerate(places.itertuples()))
    ui.panel("Highest fraud rates", "Share of transactions labelled fraud. Invented data, not real countries' risk.", body or "No locations in this period.", height=404)

a, b, c = st.columns([1.25, 1, 1])
with a:
    channels = data.warehouse("""SELECT p.channel, count_if(f.is_fraud_label) fraud FROM fact_transactions f JOIN dim_payment_method p USING (payment_method_key)
                                 WHERE f.event_ts >= ? GROUP BY 1 HAVING count_if(f.is_fraud_label) > 0 ORDER BY 2 DESC LIMIT 4""", (since,))
    look = {"POS": ("In-store card", "credit_card", ui.RED), "ONLINE": ("Online", "shopping_cart", ui.AMBER), "MOBILE_APP": ("Mobile app", "smartphone", ui.VIOLET), "ATM": ("Cash machine", "local_atm", ui.CYAN)}
    cases = max(1, channels.fraud.sum())
    body = ""
    for r in channels.itertuples():
        label, symbol, color = look.get(r.channel, (ui.nice(r.channel), "payments", ui.CYAN))
        body += ui.bar(label, f"{int(r.fraud):,}", r.fraud / cases, color, symbol)
    ui.panel("Fraud by channel", "Labelled fraud cases; bar length is the share of all cases", body or "No labelled fraud in this period.", height=330)
with b:
    card = data.model_card()
    if card:
        t = card["registered_test"]
        body = '<div class="fg-two">' + ui.stat("Precision", ui.pct(t["precision"]), ui.GREEN) + ui.stat("Recall", ui.pct(t["recall"]), ui.CYAN) + ui.stat("F1 score", ui.pct(t["f1"]), ui.VIOLET) + ui.stat("PR-AUC", f"{t['pr_auc']:.3f}", ui.AMBER) + "</div>"
        ui.panel("Model results", "Test period, unseen during training", body, height=330, badge=ui.pill(card["selected_model"].replace("xgboost", "XGBoost").replace("_", " "), ui.GREEN, dot=False))
    else:
        ui.panel("Model results", "No model is registered yet", "Run <code>python -m finguard train</code>.", height=330)
with c:
    recent = data.warehouse("""SELECT f.transaction_id, a.event_ts, a.amount::DOUBLE AS amount, a.fraud_probability::DOUBLE AS p FROM fact_fraud_alerts a JOIN fact_transactions f USING (transaction_key)
                               ORDER BY a.event_ts DESC, a.transaction_key LIMIT 4""")
    dot = f'<span class="fg-dot" style="--c:{ui.RED}"></span>'
    body = "".join(ui.row(r.transaction_id, f"{r.event_ts:%d %b, %H:%M}, probability {ui.pct(r.p, 0)}", f"{r.amount:,.2f}", lead=dot) for r in recent.itertuples())
    ui.panel("Latest alerts", "Flagged by the model, not blocked", body or "No alerts yet.", height=330)

weekly = data.warehouse("SELECT date_trunc('week', date)::DATE AS week, source_system, sum(transactions) n FROM mart_daily WHERE date >= ? GROUP BY ALL ORDER BY 1", (since,))
fig = go.Figure()
for source, label in data.SOURCES.items():
    d = weekly[weekly.source_system == source]
    fig.add_bar(x=d.week, y=d.n, name=label, marker={"color": ui.SOURCE_COLOR[source], "line": {"color": ui.CARD, "width": 1}}, hovertemplate="%{x|%d %b %Y}<br>%{y:,} transactions<extra>" + label + "</extra>")
fig.update_layout(barmode="stack")
left, right = st.columns([2.1, 1])
with left:
    ui.show(fig, "Transactions per week")
risk = data.warehouse("SELECT risk_category, sum(transactions) n, sum(labelled_fraud) f FROM mart_risk_distribution GROUP BY 1").set_index("risk_category")
with right:
    names = [r for r in ("High", "Medium", "Low") if r in risk.index]
    rate = [float(risk.f[r] / risk.n[r]) for r in names]
    ui.show(ui.hbar(names, rate, [ui.RISK[r] for r in names], [ui.pct(v, 2) for v in rate], "%{y}: %{x:.2%}<extra></extra>").update_xaxes(tickformat=".0%", range=[0, 1.25]), "Labelled fraud by risk level, all data")
st.caption(f"Alert precision in unseen periods: {ui.pct(precision)}. Silver quality score: {quality:.1f} of 100. PaySim covers 30 simulated days, so weekly volume rises in June.")
