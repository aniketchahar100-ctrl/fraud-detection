"""Fraud detection: four explainable rules and an ML model, graded on the latest month."""

import altair as alt
import pandas as pd
import streamlit as st
from shared import (
    AXIS,
    BLUE,
    INK,
    PATTERN_NAMES,
    RULE_NAMES,
    day,
    footer,
    inr,
    line_chart,
    num,
    numbers,
    pct,
    ranked_bars,
    show,
    summary,
    table,
)

s = summary()
f = s["scorecard"]["fraud"]
alerts = table("fraud_alerts")
alerts["payment_date"] = pd.to_datetime(alerts["payment_date"])
picks = table("model_picks")
test_days = (pd.Timestamp(s["last_day"]) - pd.Timestamp(f["first_test_day"])).days + 1

st.title("Fraud detection")
st.caption(f"Four SQL rules and a machine-learning model, graded on the latest month "
           f"({day(f['first_test_day'])} to {day(s['last_day'])}, {num(f['test_payments'])} payments) against "
           f"an answer key the pipeline never sees. Fraud is under 1% of payments.")

# ---- headline: what the fraud team runs, rules + model
both = f["both"]
c = st.columns(4)
c[0].metric("Fraud payments caught", pct(both["recall"]), border=True, height="stretch",
            help=f"{num(both['caught'])} of {num(both['fraud'])} fraud payments in the test month.")
c[1].metric("Stolen money caught", pct(both["value_recall"]), border=True, height="stretch",
            help="Share of the rupees in fraud payments that were flagged.")
c[2].metric("Alerts that were fraud", pct(both["precision"]), border=True, height="stretch",
            help="Precision: of every 100 alerts reviewed, how many were really fraud.")
c[3].metric("Alerts per day to review", f"{both['alerts'] / test_days:.0f}", border=True, height="stretch",
            help=f"{num(both['alerts'])} alerts over {test_days} days.")
st.caption("These are for rules and model together, the setup real fraud teams run.")

# ---- rules vs model
st.subheader("Rules and the model are best together")
st.caption("Same month, same number of alerts for the rules and the model alone. The model catches more fraud "
           "payments; the rules catch more of the money, because big unusual purchases are their strength.")
rows = [("SQL rules", f["rules"]), ("ML model, same number of alerts", f["model"]),
        ("Rules + model together", f["both"]), ("ML model with perfect labels *", f["oracle"])]
compare = pd.DataFrame([{"Approach": name, "Alerts": g["alerts"], "Fraud caught (recall)": 100 * g["recall"],
                         "Stolen money caught": 100 * g["value_recall"],
                         "Alerts that were fraud (precision)": 100 * g["precision"],
                         "Innocent look-alikes flagged": g["lookalikes_flagged"]} for name, g in rows])


def meter(label):
    """A bar from 0 to 100% with the number beside it, one decimal everywhere."""
    return st.column_config.ProgressColumn(label, format="%.1f%%", min_value=0, max_value=100)


st.dataframe(compare, hide_index=True, column_config={
    "Fraud caught (recall)": meter("Fraud caught (recall)"),
    "Stolen money caught": meter("Stolen money caught"),
    "Alerts that were fraud (precision)": meter("Alerts that were fraud (precision)"),
    "Alerts": st.column_config.NumberColumn(format="localized"),
})
st.caption(f"\\* Trained on the answer key, which no real company has. The model the pipeline runs learns from "
           f"chargebacks: customers disputing payments weeks later, for only part of the fraud. That costs "
           f"{100 * (f['oracle']['recall'] - f['model']['recall']):.1f} points of recall. "
           f"Model ranking quality (PR-AUC): {f['model_pr_auc']:.2f}, where chance would be "
           f"{f['rules']['fraud'] / f['test_payments']:.3f}.")

# ---- the business question: how many alerts a day are worth reviewing?
b = f.get("budget")
if b:
    cur, best = b["current"], b["best"]
    gain_month = (best["net_per_day"] - cur["net_per_day"]) * b["days"]
    if best["alerts_per_day"] > cur["alerts_per_day"] * 1.1 and gain_month > 0:
        st.subheader(f"Reviewing {best['alerts_per_day']:.0f} alerts a day instead of {cur['alerts_per_day']:.0f} "
                     f"would save {inr(100 * gain_month)} more a month")
    else:
        st.subheader(f"Today's {cur['alerts_per_day']:.0f} alerts a day is close to the best review budget")
    st.caption(f"Each alert costs about ₹{b['cost_per_alert']:.0f} to review: an analyst's time (₹4.4 L average "
               f"salary plus overheads, {b['minutes_per_alert']:.0f} minutes per alert). A fraud payment caught is assumed stopped, saving "
               "its amount. Net savings = fraud stopped minus review cost; the nuisance to genuine customers flagged "
               "by mistake is not priced in, which the cost check below the chart covers. Alerts are worked in "
               "order: rule alerts first, then the model's riskiest picks, so today's setup is the first "
               f"{cur['alerts_per_day']:.0f} a day.")
    c = st.columns(3)
    c[0].metric("Stolen money stopped", pct(best["value_recall"]), border=True, height="stretch",
                delta=f"{100 * (best['value_recall'] - cur['value_recall']):+.1f} points vs today",
                help=f"At {best['alerts_per_day']:.0f} alerts a day. Today: {pct(cur['value_recall'])}.")
    c[1].metric("Net savings per day", inr(100 * best["net_per_day"]), border=True, height="stretch",
                delta=f"{inr(100 * (best['net_per_day'] - cur['net_per_day']))} vs today",
                help=f"Fraud stopped minus review cost. Today: {inr(100 * cur['net_per_day'])} a day.")
    c[2].metric("Analysts needed", f"{best['analysts']:.0f}", border=True, height="stretch",
                delta=f"{best['analysts'] - cur['analysts']:+.0f} vs today", delta_color="off",
                help=f"At {b['minutes_per_alert']:.0f} minutes an alert and {b['hours_per_day']:.0f} hours of "
                     f"reviewing a day. Today: {cur['analysts']:.1f}.")

    curve = table("alert_budget")
    marks = pd.DataFrame([{"alerts_per_day": cur["alerts_per_day"], "net_per_day": cur["net_per_day"],
                           "label": f"Today: {cur['alerts_per_day']:.0f} a day", "dx": 10, "dy": 4, "align": "left"},
                          {"alerts_per_day": best["alerts_per_day"], "net_per_day": best["net_per_day"],
                           "label": f"Best: {best['alerts_per_day']:.0f} a day", "dx": 0, "dy": 16, "align": "center"}])
    hover = alt.selection_point(nearest=True, on="pointerover", fields=["alerts_per_day"], empty=False,
                                clear="pointerout")
    base = alt.Chart(curve).encode(x=alt.X("alerts_per_day:Q", title="Alerts reviewed per day",
                                           axis=alt.Axis(grid=False, tickCount=6)))
    line = base.mark_line(color=BLUE, strokeWidth=2).encode(
        y=alt.Y("net_per_day:Q", title="Net savings per day (₹)", axis=alt.Axis(format=",.0f", tickCount=5)))
    rule = base.mark_rule(color=AXIS).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)),
        tooltip=[alt.Tooltip("alerts_per_day:Q", title="Alerts a day"),
                 alt.Tooltip("net_per_day:Q", title="Net savings a day (₹)", format=",.0f"),
                 alt.Tooltip("stopped_per_day:Q", title="Fraud stopped a day (₹)", format=",.0f"),
                 alt.Tooltip("review_cost_per_day:Q", title="Review cost a day (₹)", format=",.0f"),
                 alt.Tooltip("value_recall:Q", title="Share of stolen money stopped", format=".1%")]).add_params(hover)
    pts = alt.Chart(marks).encode(x="alerts_per_day:Q", y="net_per_day:Q")
    show(alt.layer(line, rule,
                   pts.mark_circle(color=BLUE, size=80, stroke="#ffffff", strokeWidth=2),
                   *[pts.transform_filter(alt.datum.label == m.label)
                     .mark_text(dx=m.dx, dy=m.dy, align=m.align, fontSize=12, fontWeight=600, color=INK)
                     .encode(text="label:N") for m in marks.itertuples()]),
         height=280)
    gain = best["net_per_day"] - cur["net_per_day"]
    enough = curve[(curve["alerts_per_day"] > cur["alerts_per_day"])
                   & (curve["net_per_day"] >= cur["net_per_day"] + 0.9 * gain)]
    if gain > 0 and len(enough):
        e = enough.iloc[0]
        st.caption(f"The curve is flat near the top: {e['alerts_per_day']:.0f} alerts a day already gets 90% of the "
                   f"gain ({inr(100 * e['net_per_day'])} a day, {e['analysts']:.0f} analysts), a cheaper first step "
                   f"than going straight to {best['alerts_per_day']:.0f}.")
    sens = pd.DataFrame(b["sensitivity"])
    worth = sens[sens["alerts_per_day"] > 1.1 * cur["alerts_per_day"]]      # clearly more, not a tie
    if len(worth):
        st.caption(f"Still worth reviewing more than today even if a review cost "
                   f"₹{worth['cost_per_alert'].max():.0f} ({worth['cost_per_alert'].max() / b['cost_per_alert']:.0f}x "
                   f"the estimate): the best budget would then be {worth.iloc[-1]['alerts_per_day']:.0f} a day.")
    numbers(pd.DataFrame({
        "Cost per review (₹)": sens["cost_per_alert"],
        "Best alerts per day": sens["alerts_per_day"].round(0),
        "Stolen money stopped (%)": 100 * sens["value_recall"],
        "Net savings per day (₹)": sens["net_per_day"],
        "Today's net savings per day (₹)": sens["current_net_per_day"],
    }), label="Show the numbers: what if reviews cost more or less?", column_config={
        "Cost per review (₹)": st.column_config.NumberColumn(format="%.0f"),
        "Best alerts per day": st.column_config.NumberColumn(format="%.0f"),
        "Stolen money stopped (%)": st.column_config.NumberColumn(format="%.1f%%"),
        "Net savings per day (₹)": st.column_config.NumberColumn(format="localized"),
        "Today's net savings per day (₹)": st.column_config.NumberColumn(format="localized")})

# ---- by pattern
pat = 100 * pd.DataFrame({name: g["recall_by_pattern"] for name, g in
                          [("SQL rules", f["rules"]), ("ML model", f["model"]), ("Rules + model", f["both"])]})
pat.index = pat.index.map(PATTERN_NAMES)
hardest = pat["Rules + model"].idxmin()
st.subheader(f"Hardest to catch: {hardest.lower()} ({pat.loc[hardest, 'Rules + model']:.0f}% caught)")
st.caption("Share of each kind of fraud caught. Unusual-amount fraud hides among real electronics purchases, "
           "which are big for everyone.")
st.dataframe(pat.reset_index(names="Kind of fraud"), hide_index=True,
             column_config={c: meter(c) for c in pat.columns})

# ---- alert volume
daily = alerts.groupby("payment_date").size().rename("alerts").reset_index()
rule_counts = pd.DataFrame({"rule": list(RULE_NAMES.values()),
                            "alerts": [alerts[f"rule_{k.lower()}"].sum() for k in RULE_NAMES]})
rule_counts["label"] = rule_counts["alerts"].map(num)
st.subheader(f"The rules raise about {daily['alerts'].median():.0f} alerts a day; "
             f"{rule_counts.sort_values('alerts').iloc[-1]['rule'].lower()} raises the most")
st.caption("The first days are quiet because the rules compare each payment with the customer's history, "
           "and at the start there is none yet.")
left, right = st.columns([3, 2])
with left:
    st.markdown("**Rule alerts per day**")
    show(line_chart(daily, "payment_date", "alerts", "Alerts",
                    tooltip=[alt.Tooltip("payment_date:T", title="Day", format="%a %-d %b"),
                             alt.Tooltip("alerts:Q", title="Alerts")]), height=230)
with right:
    st.markdown("**Alerts by rule** (one payment can break several)")
    show(ranked_bars(rule_counts, "rule", "alerts", "label", x_title=None,
                     tooltip=[alt.Tooltip("rule:N", title="Rule"), alt.Tooltip("alerts:Q", title="Alerts", format=",")]),
         height=200)
numbers(daily.rename(columns={"payment_date": "Day", "alerts": "Alerts"}),
        column_config={"Day": st.column_config.DateColumn(format="D MMM YYYY")})

# ---- review queue
st.subheader("Review queue: rule alerts, riskiest first by model score")
chosen = st.multiselect("Rule", list(RULE_NAMES), format_func=RULE_NAMES.get, placeholder="All rules")
q = alerts if not chosen else alerts[alerts[[f"rule_{r.lower()}" for r in chosen]].any(axis=1)]
q = q.sort_values("fraud_score", ascending=False)
st.caption(f"{num(len(q))} alerts, {inr(q['amount_paise'].sum())} flagged")
score_col = st.column_config.ProgressColumn("Model score", format="%.2f", min_value=0, max_value=1)
st.dataframe(pd.DataFrame({
    "When": q["created_at"], "Customer": q["customer_id"], "Shop type": q["merchant_category"],
    "Amount (₹)": q["amount_paise"] / 100, "Rules broken": q["reasons"],
    "Payments in last 10 min": q["payments_last_10min"], "Travel speed (km/h)": q["implied_speed_kmh"],
    "x usual spend": q["amount_vs_typical"], "Model score": q["fraud_score"],
}), hide_index=True, height=380, column_config={
    "When": st.column_config.DatetimeColumn(format="D MMM, HH:mm"),
    "Amount (₹)": st.column_config.NumberColumn(format="localized"),
    "Travel speed (km/h)": st.column_config.NumberColumn(format="localized"),
    "Model score": score_col,
})

# ---- what the model adds
extra_fraud = f["both"]["caught"] - f["rules"]["caught"]
quick = (picks["payments_last_10min"] >= 1).mean()
st.subheader(f"What the model adds: {num(len(picks))} more alerts, catching {num(extra_fraud)} fraud payments "
             f"the rules missed")
st.caption(f"The model's top picks in the test month that broke no rule. {pct(quick, 0)} came minutes after "
           f"another payment by the same customer, usually the start of a burst before the velocity rule's "
           f"threshold; {pct(picks['is_new_device'].mean(), 0)} came from a new device; "
           f"{pct((picks['merchant_category'] == 'Electronics').mean(), 0)} were at electronics shops."
           + (" The very highest scores are city changes just under the travel rule's 500 km/h limit."
              if picks.head(20)["city_changed"].mean() > 0.5 else ""))
st.dataframe(pd.DataFrame({
    "When": picks["created_at"], "Customer": picks["customer_id"], "Shop type": picks["merchant_category"],
    "Amount (₹)": picks["amount_paise"] / 100, "Model score": picks["fraud_score"],
    "Payments in last 10 min": picks["payments_last_10min"], "New device": picks["is_new_device"],
    "x usual spend": picks["amount_vs_typical"], "City changed": picks["city_changed"],
    "Travel speed (km/h)": picks["implied_speed_kmh"],
}).head(200), hide_index=True, height=320, column_config={
    "When": st.column_config.DatetimeColumn(format="D MMM, HH:mm"),
    "Amount (₹)": st.column_config.NumberColumn(format="localized"),
    "Model score": score_col,
    "Travel speed (km/h)": st.column_config.NumberColumn(format="localized"),
})
footer()
