import data
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import ui

from finguard.ml.models import LABELS

ui.page("Machine learning", "Model comparison on the newest 20% of each source, which no model saw during training")
card = data.model_card()
if card is None:
    st.info("No model is registered yet. Run `python -m finguard train`.")
    st.stop()
best, test = card["selected_model"], card["registered_test"]
ui.tiles([("Registered model", LABELS[best].split(" (")[0], "Chosen by PR-AUC on the validation period"), ("Test PR-AUC", f"{test['pr_auc']:.3f}", f"Random guessing would give {test['base_rate']:.4f}"),
          ("Precision", ui.pct(test["precision"]), f"{test['tp']:,} of {test['tp'] + test['fp']:,} alerts were labelled fraud"), ("Recall", ui.pct(test["recall"]), f"{test['tp']:,} of {test['frauds']:,} labelled frauds were found")])

table = pd.DataFrame([{"Model": LABELS[n], "Precision": m["test"]["precision"], "Recall": m["test"]["recall"], "F1": m["test"]["f1"], "ROC-AUC": m["test"]["roc_auc"],
                       "PR-AUC": m["test"]["pr_auc"], "Training (s)": m["fit_seconds"], "Scoring (µs per transaction)": m["microseconds_per_transaction"]} for n, m in card["models"].items()]).sort_values("PR-AUC", ascending=False)
left, right = st.columns([1, 1])
with left:
    ui.show(ui.hbar(table["Model"], table["PR-AUC"], ui.CYAN, [f"{v:.3f}" for v in table["PR-AUC"]]).update_xaxes(range=[0, 1.12]), "Test PR-AUC by model")
with right:
    fig = go.Figure()
    for (name, color) in zip(("xgboost", "logistic_regression", "isolation_forest"), (ui.CYAN, ui.AMBER, ui.VIOLET), strict=True):
        c = card["models"][name]["pr_curve"]
        fig.add_scatter(x=c["recall"], y=c["precision"], name=LABELS[name], mode="lines", line={"color": color, "width": 2}, hovertemplate="Recall %{x:.2f}<br>Precision %{y:.2f}<extra></extra>")
    fig.update_xaxes(title="Recall")
    fig.update_yaxes(title="Precision", range=[0, 1.03])
    ui.show(fig, "Precision and recall trade-off")
st.dataframe(table, hide_index=True, width="stretch", column_config={**{c: st.column_config.NumberColumn(format="%.3f") for c in ("Precision", "Recall", "F1", "ROC-AUC", "PR-AUC")},
             "Training (s)": st.column_config.NumberColumn(format="%.1f"), "Scoring (µs per transaction)": st.column_config.NumberColumn(format="%.1f")})
st.caption("Accuracy is not shown: predicting \"never fraud\" would score above 99% and find nothing.")

left, right = st.columns([1, 1])
with left:
    name = st.selectbox("Confusion matrix for", list(card["models"]), index=list(card["models"]).index(best), format_func=LABELS.get)
    m = card["models"][name]["test"]
    z = [[m["tn"], m["fp"]], [m["fn"], m["tp"]]]
    share = [[v / max(1, sum(row)) for v in row] for row in z]
    fig = go.Figure(go.Heatmap(z=share, x=["Predicted legitimate", "Predicted fraud"], y=["Actually legitimate", "Actually fraud"], colorscale=[[i / 4, c] for i, c in enumerate(ui.SEQUENTIAL)],
                               zmin=0, zmax=1, showscale=False, xgap=3, ygap=3, hovertemplate="%{y}, %{x}: %{z:.2%}<extra></extra>"))
    for i, row in enumerate(z):
        for j, v in enumerate(row):
            fig.add_annotation(x=j, y=i, text=f"<b>{v:,}</b><br>{share[i][j]:.1%} of row", showarrow=False, font={"color": ui.CARD if share[i][j] > 0.7 else ui.INK, "size": 14})
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False)
    ui.show(fig, "Confusion matrix, test period", legend=False)
with right:
    top = [r for r in card["importance"] if r["pr_auc_drop"] > 0][:12]
    st.markdown('<div style="height:4.9rem"></div>', unsafe_allow_html=True)
    ui.show(ui.hbar([ui.nice(r["feature"]) for r in top], [r["pr_auc_drop"] for r in top], ui.CYAN, [f"{r['pr_auc_drop']:.3f}" for r in top]).update_xaxes(range=[0, top[0]["pr_auc_drop"] * 1.2]),
            "Feature importance: PR-AUC lost when shuffled", height=360)

st.subheader("Performance by source")
rows = [{"Source": {"finbank": "Generated bank", "paysim": "PaySim", "banksim": "BankSim"}[d], "Test transactions": v["rows"], "Labelled fraud": v["frauds"], "Base rate": v["base_rate"],
         "Precision": v["precision"], "Recall": v["recall"], "F1": v["f1"], "PR-AUC": v["pr_auc"]} for d, v in card["registered_test_by_domain"].items()]
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={"Base rate": st.column_config.NumberColumn(format="percent"), "Test transactions": st.column_config.NumberColumn(format="localized"),
             **{c: st.column_config.NumberColumn(format="%.3f") for c in ("Precision", "Recall", "F1", "PR-AUC")}})
st.caption("PaySim is easier than real fraud because its fraudsters empty the whole account. Results on the generated bank show that programmed patterns were recovered, not real-world performance.")
