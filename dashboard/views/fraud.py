"""Fraud detection: four explainable rules and an ML model, graded on the latest month."""

import altair as alt
import pandas as pd
import streamlit as st
from shared import (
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
           f"chargebacks: customers disputing payments weeks later, for only part of the fraud. That costs just "
           f"{100 * (f['oracle']['recall'] - f['model']['recall']):.1f} points of recall. "
           f"Model ranking quality (PR-AUC): {f['model_pr_auc']:.2f}, where chance would be "
           f"{f['rules']['fraud'] / f['test_payments']:.3f}.")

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
