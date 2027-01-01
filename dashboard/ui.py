"""Shared look: dark theme, page header, metric cards, list cards, chart defaults."""
from __future__ import annotations

import html

import data
import plotly.graph_objects as go
import streamlit as st

RED, AMBER, CYAN, VIOLET, GREEN, PINK = "#ff3b5f", "#f5a300", "#1fb6d4", "#8b5cf6", "#12c48b", "#f291bd"
INK, MUTED, GRID, AXIS, CARD, LINE = "#f4f5f7", "#98a0ad", "#1c212b", "#2b313d", "#0f1218", "#1e232d"
SEQUENTIAL = ["#131823", "#0e3540", "#0f5a6b", "#148ba3", "#1fb6d4"]
RISK = {"Low": "#566074", "Medium": AMBER, "High": RED}        # red always means fraud or high risk
SOURCE_COLOR = {"card_gateway": CYAN, "core_banking": AMBER, "paysim": VIOLET, "banksim": PINK}

CSS = """
<style>
.block-container {padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1480px;}
header[data-testid="stHeader"] {background: transparent;}
.stAppDeployButton {display: none;}
.fg-i {font-family: 'Material Symbols Rounded'; font-weight: 400; font-size: 1.15rem; line-height: 1; letter-spacing: normal; text-transform: none; white-space: nowrap; font-feature-settings: 'liga';}
.fg-title {font-size: 1.5rem; font-weight: 700; color: #f4f5f7; line-height: 1.3;}
.fg-sub {color: #98a0ad; font-size: .9rem; margin-bottom: 1rem;}
.fg-head {display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; flex-wrap: wrap;}
.fg-pill {display: inline-flex; align-items: center; gap: .45rem; border-radius: 9px; padding: .35rem .8rem; font-size: .82rem; font-weight: 600; white-space: nowrap;
          color: var(--c); background: color-mix(in srgb, var(--c) 13%, transparent); border: 1px solid color-mix(in srgb, var(--c) 28%, transparent);}
.fg-dot {width: 7px; height: 7px; border-radius: 50%; background: var(--c); display: inline-block; flex: none;}
.fg-grid {display: grid; gap: .9rem; margin-bottom: .4rem; grid-template-columns: repeat(auto-fit, minmax(var(--w, 172px), 1fr));}
.fg-card, div[data-testid="stPlotlyChart"] {background: #0f1218; border: 1px solid #1e232d; border-radius: 14px;}
.fg-tile {position: relative; padding: 1rem 1.1rem; min-height: 122px;}
.fg-tile .l {color: #98a0ad; font-size: .82rem; padding-right: 2.8rem;}
.fg-tile .v {color: #f4f5f7; font-size: 1.55rem; font-weight: 700; line-height: 1.45; white-space: nowrap;}
.fg-tile .n {color: #98a0ad; font-size: .78rem; line-height: 1.35;}
.fg-tile.hot {background: linear-gradient(135deg, #3a0f1c, #210c14); border-color: #5a1a2a;}
.fg-tile.hot .v {color: #ff6b87;} .fg-tile.hot .l, .fg-tile.hot .n {color: #d0a9b2;}
.fg-ico {position: absolute; right: .95rem; top: .95rem; width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center;
         color: var(--c); background: color-mix(in srgb, var(--c) 20%, transparent);}
.fg-panel {padding: 1.05rem 1.15rem; margin-bottom: .9rem;}
.fg-panel h4 {font-size: 1.05rem; font-weight: 700; color: #f4f5f7; margin: 0; padding: 0;}
.fg-panel .s {color: #98a0ad; font-size: .8rem; margin: .1rem 0 .8rem 0;}
.fg-row {display: flex; align-items: center; gap: .75rem; border: 1px solid #1e232d; background: #131720; border-radius: 11px; padding: .5rem .8rem; margin-bottom: .55rem;}
.fg-row.hot {background: #2a0f18; border-color: #4c1a28;}
.fg-row .m {flex: 1; min-width: 0; color: #f4f5f7; font-size: .9rem; line-height: 1.3;} .fg-row .m small {display: block; color: #98a0ad; font-size: .76rem;}
.fg-row .r {font-weight: 700; font-size: .92rem; white-space: nowrap;}
.fg-code {font-size: .72rem; font-weight: 700; color: #c5cad3; background: #222835; border-radius: 5px; padding: .15rem .38rem;}
.fg-bar {margin-bottom: 1rem;} .fg-bar .t {display: flex; align-items: center; gap: .7rem; color: #f4f5f7; font-size: .9rem; margin-bottom: .45rem;}
.fg-bar .t b {margin-left: auto;} .fg-bar .t .fg-i {color: var(--c); background: color-mix(in srgb, var(--c) 20%, transparent); border-radius: 7px; padding: .28rem;}
.fg-track {height: 7px; border-radius: 4px; background: #232936;} .fg-track div {height: 7px; border-radius: 4px; background: var(--c);}
.fg-two {display: grid; grid-template-columns: 1fr 1fr; gap: .7rem;}
.fg-stat {background: #131720; border: 1px solid #1e232d; border-radius: 11px; text-align: center; padding: 1rem .4rem;}
.fg-stat b {display: block; font-size: 1.35rem; color: var(--c);} .fg-stat span {color: #98a0ad; font-size: .78rem;}
h3 {font-size: 1.1rem !important; color: #f4f5f7 !important; padding-top: 1rem !important;}
div[data-testid="stPlotlyChart"] {overflow: hidden;}
/* Slim icon menu that opens on hover or keyboard focus. Below 768px Streamlit's own menu is used. */
@media (min-width: 768px) {
  section[data-testid="stSidebar"][data-collapsed="false"] {width: 84px !important; min-width: 84px !important; overflow: visible; z-index: 100;}
  section[data-testid="stSidebar"][data-collapsed="false"] > div:not([data-testid="stSidebarContent"]) {display: none;}
  [data-collapsed="false"] > [data-testid="stSidebarContent"] {position: absolute; inset: 0 auto 0 0; width: 84px !important; overflow: hidden; background: #0b0d12; border-right: 1px solid #1e232d; transition: width .18s ease;}
  [data-collapsed="false"]:is(:hover, :focus-within) > [data-testid="stSidebarContent"] {width: 250px !important; box-shadow: 12px 0 30px #000a;}
  [data-testid="stSidebarContent"] > div {width: 250px;}
  [data-collapsed="false"]:not(:hover, :focus-within) :is([data-testid="stSidebarUserContent"], [data-testid="stSidebarNavSeparator"], [data-testid="stSidebarCollapseButton"]) {opacity: 0;}
  [data-collapsed="false"]:not(:hover, :focus-within) [data-testid="stSidebarHeader"] img {clip-path: inset(0 76% 0 0);}
  [data-collapsed="false"]:not(:hover, :focus-within) a[data-testid="stSidebarNavLink"] {width: 46px;}
  [data-collapsed="false"]:not(:hover, :focus-within) a[data-testid="stSidebarNavLink"] > span:last-child {opacity: 0;}
}
a[data-testid="stSidebarNavLink"] {padding: .6rem .75rem; margin: .2rem 0; border-radius: 11px; gap: 1rem; border: 1px solid transparent;}
a[data-testid="stSidebarNavLink"][aria-current="page"] {background: #2a0f18; border-color: #5a1a2a;}
a[data-testid="stSidebarNavLink"][aria-current="page"] :is(span, p) {color: #ff6b87 !important;}
</style>
"""

# Icon and colour of each metric card, so a measure looks the same on every page.
ICON = {
    "Suspicious transactions": ("gpp_maybe", RED), "Confirmed fraud cases": ("front_hand", AMBER), "Fraud detection rate": ("check_circle", GREEN), "Alert precision": ("target", CYAN),
    "Transactions": ("receipt_long", CYAN), "Transaction value": ("payments", VIOLET), "Pipeline health": ("monitor_heart", GREEN), "Silver quality score": ("verified", VIOLET),
    "Registered model": ("model_training", VIOLET), "Test PR-AUC": ("show_chart", CYAN), "Precision": ("target", GREEN), "Recall": ("radar", AMBER),
    "Bronze records": ("inventory_2", AMBER), "Silver records": ("cleaning_services", CYAN), "Gold facts": ("database", GREEN), "Quarantined records": ("block", RED),
    "Pipeline runs": ("sync", VIOLET), "Median run time": ("timer", CYAN), "Throughput": ("bolt", AMBER), "Files processed": ("description", GREEN),
    "Applied layout": ("grid_view", VIOLET), "Total query time": ("speed", GREEN), "Silver files": ("folder_zip", AMBER), "Silver storage": ("hard_drive", CYAN),
    "Fraud probability": ("percent", RED), "Risk score": ("gpp_maybe", AMBER), "Actual label": ("label", VIOLET), "Amount": ("payments", CYAN),
}


def icon(name: str) -> str:
    return f'<span class="fg-i" aria-hidden="true">{name}</span>'


def pill(text: str, color: str, dot: bool = True) -> str:
    return f'<span class="fg-pill" style="--c:{color}">{"<span class=fg-dot></span>" if dot else ""}{html.escape(text)}</span>'


def page(title: str, subtitle: str) -> None:
    last = data.ops("SELECT status FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
    status = "no runs yet" if last.empty else str(last.status[0]).lower()
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f'<div class="fg-head"><div><div class="fg-title">{html.escape(title)}</div><div class="fg-sub">{html.escape(subtitle)}</div></div>'
                f'{pill("Last pipeline run: " + status, GREEN if status == "success" else AMBER)}</div>', unsafe_allow_html=True)


def tiles(items: list[tuple[str, str, str]], highlight: str | None = None) -> None:
    cards = []
    for label, value, note in items:
        name, color = ICON.get(label, ("monitoring", CYAN))
        cards.append(f'<div class="fg-card fg-tile{" hot" if label == highlight else ""}"><div class="l">{html.escape(label)}</div><div class="v">{html.escape(value)}</div>'
                     f'<div class="n">{html.escape(note)}</div><div class="fg-ico" style="--c:{color}">{icon(name)}</div></div>')
    width = 172 if len(cards) == 5 else 240      # five cards in one row, otherwise rows of four
    st.markdown(f'<div class="fg-grid" style="--w:{width}px">{"".join(cards)}</div>', unsafe_allow_html=True)


def panel(title: str, subtitle: str, body: str, height: int | None = None, badge: str = "") -> None:
    size = f' style="min-height:{height}px"' if height else ""
    st.markdown(f'<div class="fg-card fg-panel"{size}><div class="fg-head"><h4>{html.escape(title)}</h4>{badge}</div><div class="s">{html.escape(subtitle)}</div>{body}</div>', unsafe_allow_html=True)


def row(main: str, small: str, right: str, color: str = INK, lead: str = "", hot: bool = False) -> str:
    return (f'<div class="fg-row{" hot" if hot else ""}">{lead}<div class="m">{html.escape(main)}<small>{html.escape(small)}</small></div>'
            f'<div class="r" style="color:{color}">{html.escape(right)}</div></div>')


def bar(label: str, value: str, share: float, color: str, name: str) -> str:
    return (f'<div class="fg-bar" style="--c:{color}"><div class="t">{icon(name)}{html.escape(label)}<b>{html.escape(value)}</b></div>'
            f'<div class="fg-track"><div style="width:{100 * min(1.0, share):.1f}%"></div></div></div>')


def stat(label: str, value: str, color: str) -> str:
    return f'<div class="fg-stat" style="--c:{color}"><b>{html.escape(value)}</b><span>{html.escape(label)}</span></div>'


def area(fig: go.Figure, x, y, name: str, color: str, hover: str = "%{y:,}") -> None:
    """Line with a fading fill. Curves are only lightly smoothed, so they pass through every measured point."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    fig.add_scatter(x=x, y=y, name=name, mode="lines", line={"color": color, "width": 2.4, "shape": "spline", "smoothing": 0.5}, fill="tozeroy",
                    fillgradient={"type": "vertical", "colorscale": [[0, f"rgba({r},{g},{b},0)"], [1, f"rgba({r},{g},{b},.28)"]]}, hovertemplate=hover)


def show(fig: go.Figure, title: str, height: int = 330, legend: bool | None = None, key: str | None = None) -> None:
    several = legend if legend is not None else len(fig.data) > 1
    fig.update_layout(
        title={"text": title, "font": {"size": 16, "color": INK, "weight": 700}, "x": 0, "xref": "container", "pad": {"l": 18, "t": 16}, "y": 1, "yanchor": "top"}, height=height,
        margin={"l": 18, "r": 26, "t": 88 if several else 60, "b": 18}, paper_bgcolor=CARD, plot_bgcolor=CARD,
        font={"color": MUTED, "size": 12, "family": "Segoe UI, sans-serif"}, showlegend=several, bargap=0.32, bargroupgap=0.08,
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "title": None}, hoverlabel={"bgcolor": "#1b202a", "bordercolor": LINE, "font": {"color": INK}})
    fig.update_xaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True)
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False}, key=key or title)


def hbar(labels, values, color=CYAN, text=None, hover="%{y}: %{x}<extra></extra>") -> go.Figure:
    fig = go.Figure(go.Bar(x=values, y=labels, orientation="h", marker={"color": color, "cornerradius": 5}, text=text, textposition="outside",
                           textfont={"color": INK}, cliponaxis=False, hovertemplate=hover))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    return fig


def money(v: float) -> str:
    for limit, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= limit:
            return f"{v / limit:,.2f}{unit}"
    return f"{v:,.2f}"


def pct(v: float | None, digits: int = 1) -> str:
    return "n/a" if v is None or v != v else f"{100 * v:.{digits}f}%"


def nice(name: str) -> str:
    return str(name).replace("_", " ").capitalize()
