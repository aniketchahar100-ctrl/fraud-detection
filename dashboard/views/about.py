"""How it works: the pipeline behind the numbers."""

import streamlit as st
from shared import day, footer, num, summary

s = summary()
st.title("How it works")
st.caption("A batch pipeline that turns raw payment records and bank files into reconciled money and fraud alerts.")

st.graphviz_chart("""
digraph {
  rankdir=LR; bgcolor="transparent"; nodesep=0.3; ranksep=0.4;
  node [shape=box, style="rounded", fontname="Helvetica", fontsize=15, color="#c2c2c2", fontcolor="#191919", margin="0.18,0.1"];
  edge [color="#9c9c9c", arrowsize=0.7];
  gen  [label="Simulator\npayments, refunds,\nchargebacks, bank files"];
  dq   [label="Daily ingestion\n10 quality checks"];
  wh   [label="DuckDB\nwarehouse"];
  dbt  [label="dbt models\n109 tests"];
  rec  [label="Reconciliation"];
  rul  [label="Fraud rules"];
  ml   [label="ML model"];
  dash [label="Dashboard", color="#257de0", penwidth=2];
  key  [label="Answer key", style="rounded,dashed"];
  ev   [label="Grading: outputs\nvs answer key", style="rounded,dashed"];
  gen -> dq -> wh -> dbt; dbt -> rec; dbt -> rul; dbt -> ml; rec -> dash; rul -> dash; ml -> dash;
  gen -> key [style=dashed]; key -> ev [style=dashed]; ev -> dash [style=dashed];
}
""")
st.caption("Solid: the pipeline. Dashed: the grading path, which compares reconciliation, the rules and the model with the answer key. The pipeline itself never reads the answer key.")

st.subheader("What makes the data realistic")
st.markdown(f"""
- **{num(s['payments'])} payment attempts** over {day(s['first_day'])} to {day(s['last_day'])}, about 80% UPI and 20% cards.
- **Calendar:** busy evenings, quieter weekends, salary days at the start of each month, and festival spikes on Dasara, Dhanteras and Diwali.
- **Bank rules:** UPI settles the next banking day (T+1), cards in two (T+2). No settlement on Sundays, 2nd and 4th Saturdays or bank holidays. Fees are the card MDR of 1.8% plus 18% GST on the fee. The proposed UPI MDR is off, because NPCI has postponed it.
- **Money going back:** refunds (some partial) and chargebacks that arrive weeks later, some of them false claims ("friendly fraud").
- **Messy, normal behaviour:** customers retry failed payments, some use a laptop as well as a phone, some travel, and a few locations are recorded wrongly.
- **Planted problems:** bank mistakes (missing, duplicated, partial, late, wrong fee, and payments we marked failed but the bank paid), plus four kinds of fraud and innocent look-alikes. All are recorded in an answer key used only for grading.
""")

st.subheader("Calibration")
st.markdown("""
Volumes and amounts are scaled down from real Indian payments data. In November 2026 UPI processed
24.72 billion transactions worth ₹31.13 lakh crore, about ₹1,259 per payment
([Business Today](https://www.businesstoday.in/latest/trends/photo/upi-in-november-about-9500-payments-every-second-and-a-record-824-million-a-day-570538-2026-12-01),
from NPCI data). Failed-but-debited UPI merchant payments must be reversed within T+5 days, or the customer
gets ₹100 a day ([RBI circular, 2019](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=11693)).
Reviewing a fraud alert is costed at about ₹50: the ₹4.4 lakh average fraud analyst salary in India
([Payscale, 2026](https://www.payscale.com/research/IN/Job=Fraud_Analyst/Salary/ac071317/Early-Career))
plus overheads, at 10 minutes an alert.
""")

st.subheader("Tools")
st.markdown("Python · uv · Faker · DuckDB · dbt · scikit-learn · Dagster · pytest · ruff · Make · Git · GitHub Actions · Streamlit · Altair")
footer()
