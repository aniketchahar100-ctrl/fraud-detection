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

# ---- the RBI refund clock, for customers charged for a failed payment
clock = table("refund_clock")
if len(clock):
    per = (clock.groupby(["cadence_order", "cadence"])
           .agg(payments=("txn_id", "count"),
                late=("days_past_deadline", lambda d: int((d > 0).sum())),
                compensation=("compensation_paise", "sum"),
                days_to_refund=("days_to_refund", "mean"))
           .reset_index().sort_values("cadence_order"))
    per["late_share"] = per["late"] / per["payments"]
    per["compensation_text"] = per["compensation"].map(inr)
    daily, rarest = per.iloc[0], per.iloc[-1]
    on_time = ("Daily recon refunds every customer charged for a failed payment within RBI's deadline"
               if daily["late"] == 0 else
               f"Even daily recon misses RBI's refund deadline for {num(daily['late'])} payments")
    st.subheader(f"{on_time}; {rarest['cadence'].lower()} recon would owe them {rarest['compensation_text']}")
    st.caption("RBI rule: a customer debited for a failed UPI payment to a merchant must get the money back "
               "within 5 days of the payment (T+5), or is owed ₹100 for every day of delay. We only find "
               "these payments when a bank settlement file pays us for them, so how often recon runs decides "
               "how much of those 5 days is left. Assumes recon sees a bank file the morning after its date, "
               "and the customer is refunded the day after recon flags it.")
    d = clock[clock["cadence"] == daily["cadence"]]
    tight = d[d["days_left_when_flagged"] <= 1]
    c = st.columns(3)
    c[0].metric("Refunded on time, daily recon", pct(1 - daily["late_share"]), border=True, height="stretch")
    c[1].metric("Days to refund, on average", f"{daily['days_to_refund']:.1f}", border=True, height="stretch",
                help="From the payment to the customer getting their money back, with daily recon.")
    c[2].metric("Flagged with 1 day or less left", num(len(tight)), border=True, height="stretch",
                help="Refund these first: sort this queue by RBI deadline, not by amount.")
    if len(tight):
        fridays = (pd.to_datetime(tight["payment_date"]).dt.day_of_week == 4).mean()
        if fridays > 0.9:
            st.caption(f"{pct(fridays, 0)} of those were paid on a Friday and settled by the bank on Monday, so "
                       "recon flags them on Tuesday morning: refund the payments from Monday's bank file first.")
    st.caption("Compensation owed to customers under each recon schedule. Hover a bar for the late refunds.")
    show(ranked_bars(per, "cadence", "compensation", "compensation_text", x_title=None,
                     tooltip=[alt.Tooltip("cadence:N", title="Recon runs"),
                              alt.Tooltip("compensation_text:N", title="Compensation owed"),
                              alt.Tooltip("late:Q", title="Late refunds", format=","),
                              alt.Tooltip("days_to_refund:Q", title="Days to refund, average", format=".1f")]),
         height=40 * len(per) + 20)
    numbers(per.assign(compensation=lambda t: t["compensation"] / 100, late_share=lambda t: 100 * t["late_share"])
            [["cadence", "payments", "late", "late_share", "days_to_refund", "compensation"]]
            .rename(columns={"cadence": "Recon runs", "payments": "Payments", "late": "Refunded late",
                             "late_share": "Late (%)", "days_to_refund": "Days to refund (avg)",
                             "compensation": "Compensation owed (₹)"}),
            label="Show the numbers for each recon schedule",
            column_config={"Late (%)": st.column_config.NumberColumn(format="%.1f%%"),
                           "Days to refund (avg)": st.column_config.NumberColumn(format="%.1f"),
                           "Compensation owed (₹)": st.column_config.NumberColumn(format="localized")})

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
first = clock[clock["cadence_order"] == clock["cadence_order"].min()] if len(clock) else clock
deadlines = first.set_index("txn_id")["rbi_deadline"] if len(first) else pd.Series(dtype="object")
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
    "Refund by (RBI)": pd.to_datetime(q["txn_id"].map(deadlines)),
    "What to do": q["suggested_action"],
})
st.caption(f"{num(len(view))} breaks, {inr(q['break_value_paise'].sum())} at stake")
st.dataframe(view, hide_index=True, height=420, column_config={
    "Money at stake (₹)": st.column_config.NumberColumn(format="localized"),
    "Due on": st.column_config.DateColumn(format="D MMM YYYY"),
    "Paid on": st.column_config.DateColumn(format="D MMM YYYY"),
    "Refund by (RBI)": st.column_config.DateColumn(format="D MMM YYYY",
                                                help="Charged-but-failed payments only: RBI's T+5 deadline"),
    "What to do": st.column_config.TextColumn(width="large"),
})
st.download_button("Download this queue (CSV)", view.to_csv(index=False).encode(), "recon_breaks.csv",
                   "text/csv", icon=":material/download:")
footer()
