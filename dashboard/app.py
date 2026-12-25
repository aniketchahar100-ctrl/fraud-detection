"""Payments Reconciliation & Fraud Detection: the dashboard.

Run locally:   make dashboard        (or: uv run streamlit run dashboard/app.py)
On the web:    Streamlit Community Cloud, entry point dashboard/app.py
"""

import streamlit as st

st.set_page_config(page_title="Payments recon & fraud", page_icon="₹", layout="wide")

pages = st.navigation([
    st.Page("views/overview.py", title="Overview", url_path="overview", default=True),
    st.Page("views/reconciliation.py", title="Reconciliation", url_path="reconciliation"),
    st.Page("views/fraud.py", title="Fraud detection", url_path="fraud"),
    st.Page("views/about.py", title="How it works", url_path="about"),
])
pages.run()
