"""Payments Reconciliation & Fraud Detection: the dashboard.

Run locally:   make dashboard        (or: uv run streamlit run dashboard/app.py)
On the web:    Streamlit Community Cloud, entry point dashboard/app.py
"""

import streamlit as st

st.set_page_config(page_title="Payments recon & fraud", page_icon="₹", layout="wide")

# Headline tiles on laptop screens: the number shrinks to fit its tile and a long label wraps,
# instead of both being cut off ("₹72.1…"). A row of tiles wraps onto a second line rather than
# squeezing a tile below 9rem. 100cqi is the tile's own width; 2rem is its padding.
st.html("""<style>
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] [data-testid="stMetric"]) {
  display: grid !important; grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr)); }
[data-testid="stColumn"]:has([data-testid="stMetric"]) {
  container-type: inline-size; width: auto !important; min-width: 0 !important; }
[data-testid="stMetricValue"] { font-size: clamp(1.1rem, calc((100cqi - 2rem) / 4.3), 2.25rem); }
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
</style>""")

pages = st.navigation([
    st.Page("views/overview.py", title="Overview", url_path="overview", default=True),
    st.Page("views/reconciliation.py", title="Reconciliation", url_path="reconciliation"),
    st.Page("views/fraud.py", title="Fraud detection", url_path="fraud"),
    st.Page("views/about.py", title="How it works", url_path="about"),
])
pages.run()
