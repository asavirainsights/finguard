import data
import streamlit as st
import ui

ui.page("Transaction monitoring", "Search transactions and see why the model flagged them")
a, b = st.columns(2)
text = a.text_input("Transaction or customer ID", placeholder="for example FG000123456 or C000100").strip()
risk = b.multiselect("Risk category", ["High", "Medium", "Low"], default=["High"])
# Folded away, so the table stays visible on a narrow window where the filters are stacked.
with st.expander("More filters"):
    c, d, e, f = st.columns(4)
    source = c.selectbox("Source system", ["All", *data.SOURCES], format_func=lambda s: data.SOURCES.get(s, s))
    label = d.selectbox("Actual label", ["Any", "Fraud", "Legitimate"])
    minimum = e.number_input("Minimum amount", min_value=0.0, value=0.0, step=100.0)
    period = f.selectbox("Period", ["All", "Unseen by the model", "Live drop only"])

where, params = ["f.amount >= ?"], [minimum]
if text:
    where.append("(f.transaction_id = ? OR c.customer_id = ?)")
    params += [text, text]
if risk:
    where.append(f"s.risk_category IN ({', '.join('?' for _ in risk)})")
    params += risk
if source != "All":
    where.append("f.source_system = ?")
    params.append(source)
if label != "Any":
    where.append("f.is_fraud_label = ?")
    params.append(label == "Fraud")
if period != "All":
    where.append("s.data_split IN ('test','live')" if period.startswith("Unseen") else "s.data_split = 'live'")
condition = " AND ".join(where)
rows = data.warehouse(f"""WITH matching AS (
        SELECT f.transaction_key, s.fraud_probability AS p, count(*) OVER () AS matches
        FROM fact_transactions f JOIN transaction_scores s USING (transaction_key) {"JOIN dim_customer c USING (customer_key)" if text else ""}
        WHERE {condition} ORDER BY p DESC, f.transaction_key LIMIT 300)
    SELECT f.transaction_id, f.event_ts, c.customer_id, p.transaction_type, p.channel, coalesce(m.category, 'unknown') AS category, f.amount::DOUBLE AS amount,
    s.fraud_probability::DOUBLE AS probability, s.risk_score, s.risk_category, CASE WHEN f.is_fraud_label THEN 'Fraud' ELSE 'Legitimate' END AS label, s.data_split,
    f.transaction_key, f.status, f.currency, f.balance_before::DOUBLE AS balance_before, l.city, c.home_city, f.source_system, m.merchant_id, f.device_id, k.matches
    FROM matching k JOIN fact_transactions f USING (transaction_key) JOIN transaction_scores s USING (transaction_key) JOIN dim_customer c USING (customer_key)
    JOIN dim_merchant m USING (merchant_key) JOIN dim_payment_method p USING (payment_method_key) JOIN dim_location l USING (location_key)
    ORDER BY s.fraud_probability DESC, f.transaction_key""", tuple(params))
matches = int(rows.matches.iloc[0]) if len(rows) else 0
st.markdown(f"**{matches:,} matching transactions.** Showing the {len(rows)} with the highest probability. Select a row for details.")
if rows.empty:
    st.stop()
event = st.dataframe(rows, hide_index=True, width="stretch", height=360, on_select="rerun", selection_mode="single-row", key="grid",
    column_order=["transaction_id", "event_ts", "customer_id", "transaction_type", "category", "amount", "probability", "risk_score", "risk_category", "label"],
    column_config={"transaction_id": "Transaction", "event_ts": st.column_config.DatetimeColumn("Time", format="D MMM YYYY, HH:mm"), "customer_id": "Customer",
                   "transaction_type": "Type", "category": "Category", "amount": st.column_config.NumberColumn("Amount", format="localized"),
                   "probability": st.column_config.NumberColumn("Fraud probability", format="percent"),
                   "risk_score": st.column_config.ProgressColumn("Risk score", min_value=0, max_value=100, format="%d"), "risk_category": "Risk", "label": "Actual label"})
picked = event.selection.rows[0] if event.selection.rows else 0
t = rows.iloc[picked]

st.subheader(f"Transaction {t.transaction_id}")
ui.tiles([("Fraud probability", ui.pct(t.probability), "Model prediction"), ("Risk score", f"{t.risk_score} / 100", f"{t.risk_category} risk"),
          ("Actual label", t.label, "From the simulator, not used as a model input"), ("Amount", f"{t.amount:,.2f} {t.currency if t.currency != 'XXX' else ''}", f"{ui.nice(t.transaction_type)}, {t.status.lower()}")])
left, right = st.columns(2)
with left:
    st.markdown("**Why the model flagged it**")
    why = data.warehouse("SELECT reason_1, reason_2, reason_3 FROM fact_fraud_alerts WHERE transaction_key = ?", (int(t.transaction_key),))
    if len(why):
        for reason in why.iloc[0].dropna():
            st.markdown(f"- {reason}")
        st.caption("Strongest contributions to the score. They describe the model, not a proven cause.")
    else:
        st.markdown("Reasons are stored for High-risk transactions only.")
with right:
    st.markdown("**Details**")
    period_name = {"train": "training period", "validation": "validation period", "test": "test period (unseen)", "live": "live drop (unseen)"}[t.data_split]
    facts = {"Time": f"{t.event_ts:%d %b %Y, %H:%M}", "Customer": t.customer_id, "Home city": t.home_city or "Not recorded", "Transaction city": t.city,
             "Merchant or payee": t.merchant_id, "Channel": ui.nice(t.channel), "Device": t.device_id or "Not recorded", "Source": data.SOURCES[t.source_system], "Model period": period_name}
    st.markdown("\n".join(f"- {k}: {v}" for k, v in facts.items()))
