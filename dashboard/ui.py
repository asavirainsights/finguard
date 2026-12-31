"""Shared look: page header, metric tiles, chart defaults."""
from __future__ import annotations

import html

import plotly.graph_objects as go
import streamlit as st

BLUE, ORANGE, AQUA, YELLOW, MAGENTA = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
CRITICAL, WARNING, GOOD = "#dc3c3d", "#fbb315", "#0aac23"
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUES = ["#e3effc", "#b6d5f8", "#84b9f3", "#519ced", "#257de0", "#1b64be", "#0f4a96"]
RISK = {"Low": "#9dc8f7", "Medium": WARNING, "High": CRITICAL}
SOURCE_COLOR = {"card_gateway": BLUE, "core_banking": ORANGE, "paysim": AQUA, "banksim": YELLOW}

CSS = """
<style>
.block-container {padding-top: 2.6rem; padding-bottom: 3rem; max-width: 1380px;}
.fg-title {font-size: 1.65rem; font-weight: 700; color: #0f2440; margin: 0;}
.fg-sub {color: #5b6675; margin: .15rem 0 1.1rem 0; font-size: .95rem;}
.fg-tile {background: #fff; border: 1px solid #e3e8ef; border-radius: 10px; padding: .85rem 1rem; min-height: 112px; margin-bottom: .6rem;}
.fg-tile .l {color: #5b6675; font-size: .82rem;}
.fg-tile .v {color: #0f2440; font-size: 1.6rem; font-weight: 700; line-height: 1.3; white-space: nowrap;}
.fg-tile .n {color: #5b6675; font-size: .78rem; line-height: 1.3;}
h3 {font-size: 1.15rem !important; color: #0f2440 !important; padding-top: 1rem !important;}
.fg-tag {display: inline-block; border-radius: 6px; padding: .1rem .55rem; font-size: .82rem; font-weight: 600; border: 1px solid;}
div[data-testid="stPlotlyChart"] {background: #fff; border: 1px solid #e3e8ef; border-radius: 10px; padding: .35rem .5rem;}
</style>
"""


def page(title: str, subtitle: str) -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(f'<div class="fg-title">{html.escape(title)}</div><div class="fg-sub">{html.escape(subtitle)}</div>', unsafe_allow_html=True)


def tiles(items: list[tuple[str, str, str]], per_row: int = 4) -> None:
    for start in range(0, len(items), per_row):
        for column, (label, value, note) in zip(st.columns(per_row), items[start:start + per_row], strict=False):
            column.markdown(f'<div class="fg-tile"><div class="l">{html.escape(label)}</div><div class="v">{html.escape(value)}</div>'
                            f'<div class="n">{html.escape(note)}</div></div>', unsafe_allow_html=True)


def tag(text: str, color: str) -> str:
    return f'<span class="fg-tag" style="color:{INK};border-color:{color};background:{color}22">{html.escape(text)}</span>'


def show(fig: go.Figure, title: str, height: int = 330, legend: bool | None = None, key: str | None = None) -> None:
    several = legend if legend is not None else len(fig.data) > 1
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": "#0f2440"}, "x": 0.01, "y": 0.97, "yanchor": "top"}, height=height,
        margin={"l": 10, "r": 18, "t": 72 if several else 48, "b": 10}, paper_bgcolor="#fff", plot_bgcolor="#fff",
        font={"color": MUTED, "size": 12}, showlegend=several, bargap=0.3, bargroupgap=0.08,
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "title": None}, hoverlabel={"bgcolor": "#fff", "font": {"color": INK}})
    fig.update_xaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=key or title)


def hbar(labels, values, color=BLUE, text=None, hover="%{y}: %{x}<extra></extra>") -> go.Figure:
    fig = go.Figure(go.Bar(x=values, y=labels, orientation="h", marker={"color": color, "cornerradius": 4}, text=text, textposition="outside",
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
