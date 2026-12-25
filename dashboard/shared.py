"""Shared pieces for every dashboard page: data loading, number formats, chart styles.

The dashboard reads ONLY the small snapshot in dashboard/data/ (made by `make export`),
so it runs anywhere, including Streamlit Community Cloud, with no database or dbt.
"""

import json
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATA_DIR = Path(os.environ.get("DASHBOARD_DATA", Path(__file__).parent / "data"))

# Colours: a validated colour-blind-safe palette (slot 1 blue, slot 2 orange) and quiet greys.
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2 = "#191919", "#666666"           # primary and secondary text
GRID, AXIS = "#e7e7e7", "#c2c2c2"
FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"

# Plain-English names for the codes the pipeline uses
BREAK_NAMES = {
    "STATUS_MISMATCH": "Charged, but we said failed",
    "LATE": "Paid late",
    "MISSING": "Never paid",
    "DUPLICATE": "Paid twice",
    "PARTIAL": "Paid in parts",
    "AMOUNT_MISMATCH": "Wrong fee deducted",
    "MULTIPLE_LINES": "Several lines that don't add up",
    "UNKNOWN_RRN": "Unknown to us",
}
BREAK_MEANING = {
    "STATUS_MISMATCH": "The bank timed out, so we told the customer the payment failed, but their money was taken. They must get it back (RBI: within T+5 days, or ₹100 a day in compensation).",
    "LATE": "The right money arrived, but after the banking day it was due. No money lost; it counts against the bank's service level.",
    "MISSING": "Due, but the bank never paid it. The bank owes us.",
    "DUPLICATE": "The bank paid the same payment twice. The extra will be reversed; it must not be spent.",
    "PARTIAL": "Paid in two parts on different days. Adds up in the end; the late part is the risk.",
    "AMOUNT_MISMATCH": "One line, but the bank deducted the wrong fee. Raise a fee dispute.",
    "MULTIPLE_LINES": "Several bank lines for one payment that fit neither a duplicate nor a part-payment.",
    "UNKNOWN_RRN": "A bank line that matches nothing in our records.",
}
DIRECTION_NAMES = {"SHORT_PAID": "Bank owes us", "OVER_PAID": "We hold extra money", "TIMING_ONLY": "Right money, late"}
PATTERN_NAMES = {
    "burst": "Burst: many payments in minutes",
    "impossible_travel": "Impossible travel between cities",
    "new_device": "New device, bigger amount",
    "unusual_amount": "Unusual amount on resellable goods",
}
RULE_NAMES = {
    "VELOCITY": "Velocity",
    "IMPOSSIBLE_TRAVEL": "Impossible travel",
    "NEW_DEVICE": "New device",
    "UNUSUAL_AMOUNT": "Unusual amount",
}
# Real festival dates in the period, to name the busiest days
FESTIVALS = {"2026-10-20": "Dasara", "2026-11-06": "Dhanteras", "2026-11-07": "Choti Diwali",
             "2026-11-08": "Diwali", "2026-11-11": "Bhai Dooj"}


# ------------------------------------------------------------------ data
@st.cache_data
def table(name: str) -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / f"{name}.parquet")


@st.cache_data
def summary() -> dict:
    return json.loads((DATA_DIR / "summary.json").read_text())


# ------------------------------------------------------------------ formats
def inr(paise: float) -> str:
    """Rupees the Indian way: ₹1.23 Cr (crore = 1,00,00,000), ₹4.56 L (lakh = 1,00,000), else ₹7,890."""
    r = paise / 100
    if abs(r) >= 1e7:
        return f"₹{r / 1e7:,.2f} Cr"
    if abs(r) >= 1e5:
        return f"₹{r / 1e5:,.2f} L"
    return f"₹{r:,.0f}"


def num(n: float) -> str:
    return f"{n:,.0f}"


def pct(x: float, digits: int = 1) -> str:
    return f"{100 * x:.{digits}f}%"


def day(d) -> str:
    return pd.Timestamp(d).strftime("%-d %b %Y")


# ------------------------------------------------------------------ charts
def style(chart: alt.Chart, height: int = 260) -> alt.Chart:
    """Quiet, consistent chrome: hairline grid, grey axes, sans type, no frame."""
    return (chart.properties(height=height)
            .configure(font=FONT, background="#ffffff")
            .configure_view(strokeWidth=0)
            .configure_axis(gridColor=GRID, gridWidth=1, domainColor=AXIS, tickColor=AXIS,
                            labelColor=INK_2, titleColor=INK_2, labelFontSize=12, titleFontSize=12,
                            titleFontWeight="normal", labelPadding=6)
            .configure_legend(labelColor=INK_2, titleColor=INK_2, labelFontSize=12, orient="top",
                              title=None, symbolType="stroke", symbolStrokeWidth=2)
            .configure_text(font=FONT))


def show(chart: alt.Chart, height: int = 260) -> None:
    st.altair_chart(style(chart, height), width="stretch", theme=None)


def line_chart(df: pd.DataFrame, x: str, y: str, y_title: str, tooltip: list,
               labels: pd.DataFrame | None = None, y_format: str = ",.0f") -> alt.Chart:
    """One series over time, with a crosshair that snaps to the nearest day."""
    hover = alt.selection_point(nearest=True, on="pointerover", fields=[x], empty=False, clear="pointerout")
    base = alt.Chart(df).encode(x=alt.X(f"{x}:T", title=None, axis=alt.Axis(format="%-d %b", grid=False)))
    line = base.mark_line(color=BLUE, strokeWidth=2, strokeJoin="round", strokeCap="round").encode(
        y=alt.Y(f"{y}:Q", title=y_title, axis=alt.Axis(format=y_format, tickCount=5)))
    rule = base.mark_rule(color=AXIS, strokeWidth=1).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)), tooltip=tooltip).add_params(hover)
    dot = base.mark_circle(color=BLUE, size=70, stroke="#ffffff", strokeWidth=2).encode(
        y=f"{y}:Q", opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    layers = [line, rule, dot]
    if labels is not None and len(labels):
        pts = alt.Chart(labels).encode(x=f"{x}:T", y=f"{y}:Q")
        layers += [pts.mark_circle(color=BLUE, size=70, stroke="#ffffff", strokeWidth=2),
                   pts.mark_text(dy=-12, color=INK, fontSize=12, fontWeight=600).encode(text="label:N")]
    return alt.layer(*layers)


def two_lines(df: pd.DataFrame, x: str, y: str, series: str, y_title: str, tooltip: list,
              colors: dict, y_format: str = ".1f") -> alt.Chart:
    """Two series over time, each named at its end (plus a legend), one shared crosshair."""
    hover = alt.selection_point(nearest=True, on="pointerover", fields=[x], empty=False, clear="pointerout")
    scale = alt.Scale(domain=list(colors), range=list(colors.values()))
    base = alt.Chart(df).encode(x=alt.X(f"{x}:T", title=None, axis=alt.Axis(format="%-d %b", grid=False)))
    lines = base.mark_line(strokeWidth=2, strokeJoin="round", strokeCap="round").encode(
        y=alt.Y(f"{y}:Q", title=y_title, scale=alt.Scale(zero=False), axis=alt.Axis(format=y_format, tickCount=5)),
        color=alt.Color(f"{series}:N", scale=scale))
    wide = df.pivot(index=x, columns=series, values=y).reset_index()
    rule = alt.Chart(wide).mark_rule(color=AXIS).encode(
        x=f"{x}:T", opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip(f"{x}:T", title="Day", format="%a %-d %b")]
        + [alt.Tooltip(f"{s}:Q", title=s, format=y_format) for s in colors]).add_params(hover)
    last = df[df[x] == df[x].max()]
    ends = alt.Chart(last).mark_text(align="left", dx=6, fontSize=12, fontWeight=600, color=INK).encode(
        x=f"{x}:T", y=f"{y}:Q", text=f"{series}:N")
    return alt.layer(lines, rule, ends)


def ranked_bars(df: pd.DataFrame, cat: str, val: str, label: str, tooltip: list, x_title: str) -> alt.Chart:
    """Horizontal bars, biggest first, one colour, the value printed at each bar's tip."""
    order = df.sort_values(val, ascending=False)[cat].tolist()
    base = alt.Chart(df).encode(y=alt.Y(f"{cat}:N", sort=order, title=None,
                                        axis=alt.Axis(labelColor=INK, labelLimit=260, ticks=False, domain=False)))
    room = alt.Scale(domain=[0, df[val].max() * 1.18])       # space at the right for the longest tip label
    bars = base.mark_bar(color=BLUE, size=20, cornerRadiusTopRight=4, cornerRadiusBottomRight=4).encode(
        x=alt.X(f"{val}:Q", title=x_title, scale=room,
                axis=alt.Axis(labels=False, ticks=False, grid=False, domain=False)),
        tooltip=tooltip)
    text = base.mark_text(align="left", dx=6, fontSize=12, color=INK).encode(x=f"{val}:Q", text=f"{label}:N")
    return alt.layer(bars, text)


def numbers(df: pd.DataFrame, label: str = "Show the numbers", **kwargs) -> None:
    """Every chart's values as a table: nothing is readable only by hovering."""
    with st.expander(label):
        st.dataframe(df, hide_index=True, **kwargs)


def footer() -> None:
    s = summary()
    st.caption(f"Synthetic data, {day(s['first_day'])} to {day(s['last_day'])} · "
               f"snapshot made {s['generated_at']} · built with Python, DuckDB, dbt, scikit-learn and Streamlit")
