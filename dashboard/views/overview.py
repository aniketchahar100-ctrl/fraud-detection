"""Overview: how much moved, how reliably, and how much went back."""

import altair as alt
import pandas as pd
import streamlit as st
from shared import (
    BLUE,
    FESTIVALS,
    ORANGE,
    footer,
    inr,
    line_chart,
    num,
    numbers,
    pct,
    show,
    table,
    two_lines,
)

kpis = table("daily_kpis")
kpis["payment_date"] = pd.to_datetime(kpis["payment_date"])

st.title("Payments overview")
st.caption("Synthetic Indian payments, UPI and cards, at 150 merchants. "
           "Every number on these pages is produced by the pipeline; none is typed in by hand.")

# ---- one filter row, scoping everything on the page
first, last = kpis["payment_date"].min().date(), kpis["payment_date"].max().date()
start, end = st.slider("Dates", min_value=first, max_value=last, value=(first, last), format="D MMM YYYY")
k = kpis[(kpis["payment_date"].dt.date >= start) & (kpis["payment_date"].dt.date <= end)].copy()
if k.empty:
    st.info("No days in that range.")
    st.stop()

# ---- headline numbers
c = st.columns(5)
c[0].metric("Attempts", num(k["total_payments"].sum()), border=True, height="stretch",
            help="Every try counts, including retries after a failure.")
c[1].metric("Success rate", pct(k["successful_payments"].sum() / k["total_payments"].sum()), border=True, height="stretch")
c[2].metric("Value paid", inr(k["value_paise"].sum()), border=True, height="stretch",
            help="Value of successful payments. 1 crore (Cr) = 1,00,00,000 rupees; 1 lakh (L) = 1,00,000.")
c[3].metric("Refunded", inr(k["refunds_paise"].sum()), border=True, height="stretch",
            help=f"{num(k['refunds'].sum())} refunds, counted on the day the money went back.")
c[4].metric("Chargebacks", num(k["chargebacks"].sum()), border=True, height="stretch",
            help="Customers disputing a payment through their bank.")

# ---- volume over time
busiest = k.loc[k["total_payments"].idxmax()]
busy_name = FESTIVALS.get(busiest["payment_date"].strftime("%Y-%m-%d"))
typical = k["total_payments"].median()
st.subheader(f"Busiest day: {busiest['payment_date']:%-d %b}"
             + (f" ({busy_name})" if busy_name else "")
             + f", {num(busiest['total_payments'])} attempts, {busiest['total_payments'] / typical:.1f}x a typical day")
st.caption("Weekends dip, the first days of each month rise with salaries, and festivals spike.")
k["festival"] = k["payment_date"].dt.strftime("%Y-%m-%d").map(FESTIVALS)
k["value_text"] = k["value_paise"].map(inr)
# Label sparingly: Diwali week's festivals sit on neighbouring days and their names would collide,
# so name only the peak day and festivals at least 6 days away from it (the tooltip names them all).
near_peak = (k["payment_date"] - busiest["payment_date"]).abs() < pd.Timedelta(days=6)
k["label"] = k["festival"].where(~near_peak | (k["payment_date"] == busiest["payment_date"]))
if busy_name is None:
    k.loc[k["payment_date"] == busiest["payment_date"], "label"] = "Busiest day"
show(line_chart(
    k, "payment_date", "total_payments", "Payment attempts per day",
    tooltip=[alt.Tooltip("payment_date:T", title="Day", format="%a %-d %b"),
             alt.Tooltip("total_payments:Q", title="Attempts", format=","),
             alt.Tooltip("value_text:N", title="Value"),
             alt.Tooltip("festival:N", title="Festival")],
    labels=k.dropna(subset=["label"])[["payment_date", "total_payments", "label"]]), height=280)
numbers(k[["payment_date", "day_of_week", "total_payments", "successful_payments", "value_rupees",
           "median_ticket_rupees", "active_customers"]].rename(columns={
    "payment_date": "Day", "day_of_week": "Weekday", "total_payments": "Attempts",
    "successful_payments": "Successful", "value_rupees": "Value (₹)",
    "median_ticket_rupees": "Median payment (₹)", "active_customers": "Customers"}),
    column_config={"Day": st.column_config.DateColumn(format="D MMM YYYY"),
                   "Value (₹)": st.column_config.NumberColumn(format="localized")})

# ---- reliability by method
upi = k["upi_successful"].sum() / k["upi_payments"].sum()
card = k["card_successful"].sum() / k["card_payments"].sum()
st.subheader(f"UPI succeeds more often than cards: {pct(upi)} vs {pct(card)} of attempts")
st.caption("Failures are mostly bank timeouts and wrong PINs for UPI, unfinished OTPs for cards. "
           "Many customers retry within a minute, which also adds attempts.")
rates = pd.concat([
    k[["payment_date", "upi_success_rate_pct"]].rename(columns={"upi_success_rate_pct": "rate"}).assign(method="UPI"),
    k[["payment_date", "card_success_rate_pct"]].rename(columns={"card_success_rate_pct": "rate"}).assign(method="Card"),
])
show(two_lines(rates, "payment_date", "rate", "method", "Success rate (%)", tooltip=[],
               colors={"UPI": BLUE, "Card": ORANGE}), height=260)
numbers(rates.pivot(index="payment_date", columns="method", values="rate").reset_index()
        .rename(columns={"payment_date": "Day", "UPI": "UPI success %", "Card": "Card success %"}),
        column_config={"Day": st.column_config.DateColumn(format="D MMM YYYY")})

# ---- money going back
st.subheader(f"{num(k['refunds'].sum())} refunds and {num(k['chargebacks'].sum())} chargebacks in the period")
st.caption("Two different scales, so two charts. Refunds follow sales by days; "
           "chargebacks arrive weeks later, when customers dispute.")
left, right = st.columns(2)
with left:
    st.markdown("**Refunds per day**")
    show(alt.Chart(k).mark_bar(color=BLUE, cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
        x=alt.X("payment_date:T", title=None, axis=alt.Axis(format="%-d %b", grid=False)),
        y=alt.Y("refunds:Q", title="Refunds", axis=alt.Axis(tickCount=4)),
        tooltip=[alt.Tooltip("payment_date:T", title="Day", format="%a %-d %b"),
                 alt.Tooltip("refunds:Q", title="Refunds", format=",")]), height=200)
with right:
    st.markdown("**Chargebacks per day**")
    show(alt.Chart(k).mark_bar(color=BLUE, cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
        x=alt.X("payment_date:T", title=None, axis=alt.Axis(format="%-d %b", grid=False)),
        y=alt.Y("chargebacks:Q", title="Chargebacks", axis=alt.Axis(tickCount=4)),
        tooltip=[alt.Tooltip("payment_date:T", title="Day", format="%a %-d %b"),
                 alt.Tooltip("chargebacks:Q", title="Chargebacks"),
                 alt.Tooltip("fraud_chargebacks:Q", title="Of which claim fraud")]), height=200)
numbers(k[["payment_date", "refunds", "refunds_paise", "chargebacks", "fraud_chargebacks"]]
        .assign(refunds_paise=lambda d: d["refunds_paise"] / 100)
        .rename(columns={"payment_date": "Day", "refunds": "Refunds", "refunds_paise": "Refunded (₹)",
                         "chargebacks": "Chargebacks", "fraud_chargebacks": "Claiming fraud"}),
        column_config={"Day": st.column_config.DateColumn(format="D MMM YYYY"),
                       "Refunded (₹)": st.column_config.NumberColumn(format="localized")})

footer()
