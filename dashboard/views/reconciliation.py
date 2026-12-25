"""Reconciliation: did the bank pay us exactly what it should, on the right day?"""

import altair as alt
import pandas as pd
import streamlit as st
from shared import (
    BREAK_MEANING,
    BREAK_NAMES,
    DIRECTION_NAMES,
    day,
    footer,
    inr,
    num,
    numbers,
    pct,
    ranked_bars,
    show,
    summary,
    table,
)

s = summary()
score = s["scorecard"]["recon"]
results = table("recon_summary")
breaks = table("recon_breaks").merge(table("merchants")[["merchant_id", "merchant_name"]], on="merchant_id", how="left")
breaks["break_type"] = breaks["recon_status"].map(BREAK_NAMES)

st.title("Reconciliation")
st.caption(f"Our records against the bank's settlement files, one line at a time, for sales, refunds and "
           f"chargebacks. As of the latest bank file, dated {day(s['recon_as_of'])}.")

# ---- headline numbers
lines = results["lines"].sum()
matched = results.loc[results["recon_status"] == "MATCHED", "lines"].sum()
c = st.columns(4)
c[0].metric("Lines reconciled", num(lines), border=True, height="stretch")
c[1].metric("Matched exactly", pct(matched / lines, 2), border=True, height="stretch",
            help="Right amount, on the right banking day.")
c[2].metric("Breaks to resolve", num(len(breaks)), border=True, height="stretch")
c[3].metric("Money at stake", inr(breaks["break_value_paise"].sum()), border=True, height="stretch",
            help="Missing or extra money, or for late payments the amount that came late.")
st.success(f"Graded against the answer key: found {num(score['right_type'])} of {num(score['planted'])} "
           f"planted mistakes with the right type and amount, and {num(score['false_alarms'])} false alarms.",
           icon=":material/check_circle:")

# ---- who owes whom
d = breaks.groupby("money_direction")["break_value_paise"].agg(["sum", "count"])
c = st.columns(3)
for col, key in zip(c, ["SHORT_PAID", "OVER_PAID", "TIMING_ONLY"]):
    value, count = (d.loc[key, "sum"], d.loc[key, "count"]) if key in d.index else (0, 0)
    col.metric(DIRECTION_NAMES[key], inr(value), border=True, height="stretch", help=f"{num(count)} breaks")

# ---- what kind of breaks
by_type = (breaks.groupby(["recon_status", "break_type"])
           .agg(breaks=("recon_key", "count"), value=("break_value_paise", "sum")).reset_index())
by_type["value_text"] = by_type["value"].map(inr)
by_type["meaning"] = by_type["recon_status"].map(BREAK_MEANING)
top = by_type.sort_values("value", ascending=False).iloc[0]
st.subheader(f"\"{top['break_type']}\" puts the most money at risk: {top['value_text']} across "
             f"{num(top['breaks'])} payments")
st.caption("Money at stake per type of break. Hover a bar for what it means.")
show(ranked_bars(by_type, "break_type", "value", "value_text", x_title=None,
                 tooltip=[alt.Tooltip("break_type:N", title="Break"),
                          alt.Tooltip("value_text:N", title="Money at stake"),
                          alt.Tooltip("breaks:Q", title="Breaks", format=","),
                          alt.Tooltip("meaning:N", title="What it means")]),
     height=40 * len(by_type) + 20)
numbers(by_type.sort_values("value", ascending=False)[["break_type", "breaks", "value", "meaning"]]
        .assign(value=lambda t: t["value"] / 100)
        .rename(columns={"break_type": "Break", "breaks": "Count", "value": "Money at stake (₹)",
                         "meaning": "What it means"}),
        label="Show the numbers and what each break means",
        column_config={"Money at stake (₹)": st.column_config.NumberColumn(format="localized")})

# ---- trend
due = breaks.dropna(subset=["expected_settlement_date"]).assign(
    due=lambda t: pd.to_datetime(t["expected_settlement_date"]))
due["week"] = due["due"].dt.to_period("W").dt.start_time            # weeks start on Monday
# keep only complete weeks: starting on or after the first due date, ending on or before the last
complete = (due["week"] >= due["due"].min().normalize()) & \
           (due["week"] + pd.Timedelta(days=6) <= due["due"].max().normalize())
weekly = due[complete].groupby("week").size().rename("breaks").reset_index()
st.subheader("Is the bank getting worse? Breaks per week, by the day the money was due")
st.caption("Bars of similar height mean a steady error rate. Complete weeks only: a part-week would look "
           "like an improvement. Customers charged for failed payments have no due date, so they are left out.")
weekly["week_label"] = weekly["week"].dt.strftime("%-d %b")
show(alt.Chart(weekly).mark_bar(color="#257de0", size=24, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
    x=alt.X("week_label:N", title="Week starting (Monday)", sort=weekly["week_label"].tolist(),
            axis=alt.Axis(labelAngle=0, grid=False, ticks=False)),
    y=alt.Y("breaks:Q", title="Breaks", axis=alt.Axis(tickCount=4)),
    tooltip=[alt.Tooltip("week:T", title="Week of", format="%-d %b"), alt.Tooltip("breaks:Q", title="Breaks")]),
    height=220)

# ---- the work queue
st.subheader("Work queue: every break, biggest money first")
f1, f2, f3 = st.columns([3, 1.4, 2])
kinds = f1.multiselect("Break type", sorted(breaks["break_type"].unique()), placeholder="All types")
channels = f2.segmented_control("Channel", ["UPI", "CARD"], selection_mode="multi", default=["UPI", "CARD"])
merchant = f3.text_input("Merchant name contains", placeholder="e.g. Sharma")
q = breaks
if kinds:
    q = q[q["break_type"].isin(kinds)]
if channels:
    q = q[q["channel"].isin(channels)]
if merchant:
    q = q[q["merchant_name"].fillna("").str.contains(merchant, case=False)]
q = q.sort_values("break_value_paise", ascending=False)
view = pd.DataFrame({
    "Break": q["break_type"],
    "Money at stake (₹)": q["break_value_paise"] / 100,
    "Direction": q["money_direction"].map(DIRECTION_NAMES),
    "Type": q["txn_type"].str.title(),
    "RRN": q["rrn"],
    "Merchant": q["merchant_name"],
    "Channel": q["channel"],
    "Due on": pd.to_datetime(q["expected_settlement_date"]),
    "Paid on": pd.to_datetime(q["last_settlement_date"]),
    "Banking days late": q["banking_days_late"],
    "Days overdue": q["days_overdue"],
    "What to do": q["suggested_action"],
})
st.caption(f"{num(len(view))} breaks, {inr(q['break_value_paise'].sum())} at stake")
st.dataframe(view, hide_index=True, height=420, column_config={
    "Money at stake (₹)": st.column_config.NumberColumn(format="localized"),
    "Due on": st.column_config.DateColumn(format="D MMM YYYY"),
    "Paid on": st.column_config.DateColumn(format="D MMM YYYY"),
    "What to do": st.column_config.TextColumn(width="large"),
})
st.download_button("Download this queue (CSV)", view.to_csv(index=False).encode(), "recon_breaks.csv",
                   "text/csv", icon=":material/download:")
footer()
