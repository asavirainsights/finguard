import data
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import ui

ui.page("Fraud analytics", "Where labelled fraud occurs and where the model raises alerts")
chosen = st.multiselect("Source systems", list(data.SOURCES), default=list(data.SOURCES), format_func=data.SOURCES.get)
if not chosen:
    st.info("Choose at least one source system.")
    st.stop()
marks = ", ".join("?" for _ in chosen)

weekly = data.warehouse(f"""SELECT date_trunc('week', date)::DATE AS week, sum(labelled_fraud) fraud, sum(alerts) alerts, sum(transactions) n
                            FROM mart_daily WHERE source_system IN ({marks}) GROUP BY 1 ORDER BY 1""", tuple(chosen))
fig = go.Figure()
fig.add_scatter(x=weekly.week, y=weekly.fraud, name="Labelled fraud", mode="lines+markers", line={"color": ui.ORANGE, "width": 2}, marker={"size": 7})
fig.add_scatter(x=weekly.week, y=weekly.alerts, name="Model alerts", mode="lines+markers", line={"color": ui.BLUE, "width": 2}, marker={"size": 7})
fig.update_layout(hovermode="x unified")
fig.update_yaxes(rangemode="tozero")
ui.show(fig, "Labelled fraud and model alerts per week")


def breakdown(dimension: str, title: str, limit: int = 12) -> None:
    d = data.warehouse(f"""SELECT member, sum(transactions) n, sum(labelled_fraud) fraud, sum(alerts) alerts FROM mart_breakdown
                           WHERE dimension=? AND source_system IN ({marks}) AND member <> 'Unknown' GROUP BY 1 HAVING sum(transactions) >= 200""", (dimension, *chosen))
    if d.empty:
        st.info(f"{title}: these sources do not record this information.")
        return
    d["rate"] = d.fraud / d.n
    d = d.sort_values("rate", ascending=False).head(limit)
    fig = ui.hbar([ui.nice(m) for m in d.member], d.rate, ui.BLUE, [f"{ui.pct(r, 2)}  ({int(f):,})" for r, f in zip(d.rate, d.fraud, strict=True)], "%{y}: %{x:.2%}<extra></extra>")
    fig.update_xaxes(tickformat=".1%", range=[0, float(d.rate.max()) * 1.35 or 1])
    ui.show(fig, title, height=max(230, 70 + 27 * len(d)))


left, right = st.columns(2)
with left:
    breakdown("transaction_type", "Fraud rate by transaction type (cases)")
    breakdown("merchant_category", "Fraud rate by merchant category (cases)")
with right:
    dist = data.warehouse(f"SELECT risk_band, risk_category, sum(transactions) n FROM mart_risk_distribution WHERE source_system IN ({marks}) GROUP BY ALL ORDER BY 1", tuple(chosen))
    fig = go.Figure()
    for name in ("Low", "Medium", "High"):
        d = dist[dist.risk_category == name]
        fig.add_bar(x=[f"{b * 10}-{b * 10 + (10 if b == 9 else 9)}" for b in d.risk_band], y=d.n, name=name, marker={"color": ui.RISK[name]}, hovertemplate="Score %{x}<br>%{y:,}<extra>" + name + "</extra>")
    fig.update_yaxes(type="log", title="Transactions (log scale)")
    fig.update_xaxes(title="Risk score", categoryorder="array", categoryarray=[f"{b * 10}-{b * 10 + (10 if b == 9 else 9)}" for b in range(10)])
    fig.update_layout(barmode="stack")
    ui.show(fig, "Transaction risk distribution")
    breakdown("location", "Fraud rate by location (cases)")

st.subheader("High-risk customers")
top = data.warehouse(f"""SELECT c.customer_id AS "Customer", any_value(c.segment) AS "Segment", max(r.risk_score) AS "Risk score", sum(r.alerts)::INT AS "Alerts",
    sum(r.transactions)::INT AS "Transactions", sum(r.total_amount)::DOUBLE AS "Total amount", max(r.max_probability)::DOUBLE AS "Highest probability"
    FROM fact_customer_risk r JOIN dim_customer c USING (customer_key)
    WHERE c.domain IN (SELECT DISTINCT domain FROM fact_transactions WHERE source_system IN ({marks})) GROUP BY 1 ORDER BY 3 DESC, 4 DESC, 7 DESC LIMIT 25""", tuple(chosen))
top["Segment"] = top["Segment"].where(pd.notna(top["Segment"]), "Not recorded")
st.dataframe(top, hide_index=True, width="stretch", column_config={
    "Risk score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
    "Total amount": st.column_config.NumberColumn(format="localized"), "Highest probability": st.column_config.NumberColumn(format="percent")})
st.caption("Customer risk is a heuristic: 70% highest transaction probability in a month, 30% number of alerts. Locations exist only for the generated bank.")
