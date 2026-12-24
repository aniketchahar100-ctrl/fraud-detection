{% docs __overview__ %}
# Payments Reconciliation & Fraud Detection Pipeline

A small payment company's data warehouse, built on synthetic Indian payments (UPI + cards).

**How data flows** (click *View Lineage Graph*, bottom right, to see it):

1. **Sources (`raw_*`)**: loaded daily by `make ingest`, exactly as received:
   our own records (payments, refunds, chargebacks), plus the bank's settlement
   files (quality-checked before loading; bad files are quarantined). Each bank
   line is a SALE (money in), or a REFUND or CHARGEBACK (money taken back, negative).
2. **Staging (`stg_*`)**: one tidy view per source. Renames, types, and the
   bank's text formats converted to ours (rupees to whole paise, DD-MM-YYYY to dates).
3. **Marts**: business-ready tables:
   - `fct_transactions`: one row per payment, everything joined in, including
     whether it was later refunded or disputed
   - `dim_merchant`, `dim_customer`: one row per merchant / customer
   - `daily_kpis`: one row per day: volume, success rates, value, refunds, chargebacks

Money is always stored as whole paise (integers) or exact decimals, never floats.
{% enddocs %}
