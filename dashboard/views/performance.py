import data
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import ui

from finguard.performance.optimize import lake_inventory

ui.page("Performance", "Measured query, file and storage behaviour of the lake")
result = data.optimization()
if result is None:
    st.info("No optimisation has been measured yet. Run `python -m finguard optimize`.")
    st.stop()
won, total = result["applied_layout"], result["total_ms"]
size, files = result["silver_bytes"], result["files"]
names = {"as_loaded": "Before (as loaded)", "compacted": "Compacted", "z_ordered": "Z-ordered"}
ui.tiles([("Applied layout", names[won], "Fastest over eight queries"), ("Total query time", f"{total['as_loaded']:.0f} to {total[won]:.0f} ms", f"{ui.pct(1 - total[won] / total['as_loaded'])} less than before"),
          ("Silver files", f"{files['as_loaded']} to {files[won]}", "Files per table scan"), ("Silver storage", f"{size['as_loaded'] / 1e6:.0f} to {size[won] / 1e6:.0f} MB", f"{ui.pct(1 - size[won] / size['as_loaded'])} smaller, includes ZSTD compression")])
q = pd.DataFrame(result["queries"])
order = list(dict.fromkeys(q["query"]))
left, right = st.columns(2)
for column, field, scale, title, unit in ((left, "median_ms", 1, "Median query time (ms)", "ms"), (right, "bytes_read", 1e6, "Data read per query (MB)", "MB")):
    fig = go.Figure()
    for layout, color in (("as_loaded", ui.ORANGE), ("compacted", ui.AQUA), ("z_ordered", ui.BLUE)):
        d = q[q.layout == layout].set_index("query").loc[order]
        fig.add_bar(y=[ui.nice(n) for n in order], x=d[field] / scale, name=names[layout], orientation="h", marker={"color": color, "cornerradius": 3}, hovertemplate="%{y}: %{x:.1f} " + unit + "<extra>" + names[layout] + "</extra>")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    with column:
        ui.show(fig, title, height=440)
st.caption("Medians of seven interleaved runs on this laptop with a warm file cache. All layouts returned identical answers.")
st.subheader("Recommendations")
st.dataframe(pd.DataFrame(result["recommendations"]).rename(columns={"kind": "Area", "target": "Target", "action": "Recommendation", "evidence": "Evidence when measured"}).assign(Area=lambda d: d.Area.map(ui.nice)), hide_index=True, width="stretch")
st.subheader("Storage and files")
before = pd.DataFrame(result["inventory_before"]).assign(name=lambda d: d.layer + "." + d.table).set_index("name")
now = pd.DataFrame(lake_inventory(data.SETTINGS)).assign(name=lambda d: d.layer + "." + d.table).set_index("name")
st.dataframe(pd.DataFrame({"Table": now.index, "Files before": before.files.reindex(now.index).to_numpy(), "Files now": now.files.to_numpy(), "MB before": before.bytes.reindex(now.index).to_numpy() / 1e6, "MB now": now.bytes.to_numpy() / 1e6,
             "MB on disk now, with history": now.bytes_on_disk_with_history.to_numpy() / 1e6}), hide_index=True, width="stretch", column_config={c: st.column_config.NumberColumn(format="%.2f") for c in ("MB before", "MB now", "MB on disk now, with history")})
