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
3. **Seeds + intermediate (`int_*`)**: the pipeline's own copy of the bank's rules
   (`fee_rate_card`, `bank_holidays`, `city_coordinates`), a banking calendar, what
   the bank SHOULD pay or take back for every sale, refund and chargeback, and fraud
   features for every payment.
4. **Marts**: business-ready tables:
   - `fct_transactions`: one row per payment, everything joined in, including
     whether it was later refunded or disputed
   - `dim_merchant`, `dim_customer`: one row per merchant / customer
   - `daily_kpis`: one row per day: volume, success rates, value, refunds, chargebacks
   - `recon_results`: our records vs the bank's files, one row per (txn_type, RRN), each
     labelled MATCHED, PENDING or a break type (MISSING, DUPLICATE, PARTIAL, LATE, ...)
   - `recon_breaks`: only the breaks, with the money at stake and what to do about each
   - `fraud_alerts`: payments breaking one of four explainable fraud rules (velocity,
     impossible travel, new device, unusual amount), with the evidence for each

Fraud features (`int_payment_features`) are point-in-time: each uses only earlier
payments, so the rules and the ML model (`make fraud-model`, which writes
`ml_fraud_scores`) only ever see what was known when the payment happened.

Money is always stored as whole paise (integers) or exact decimals, never floats.
{% enddocs %}
