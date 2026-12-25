-- Fraud report: what a fraud-ops lead looks at.
-- Run from zsh:   duckdb data/payments.duckdb < sql/fraud_report.sql
-- (after `make transform` and `make fraud-model`)

-- Q1: How many alerts does each rule raise, and how many payments a day must we review?
SELECT reasons,
       COUNT(*)                                     AS alerts,
       ROUND(COUNT(*) / COUNT(DISTINCT payment_date), 1) AS per_day,
       SUM(amount_paise) / 100                      AS rupees_flagged
FROM fraud_alerts
GROUP BY reasons
ORDER BY alerts DESC;

-- Q2: The 10 biggest flagged payments, with the evidence a reviewer needs.
SELECT txn_id, customer_id, created_at, merchant_category,
       amount_paise / 100 AS rupees, reasons,
       payments_last_10min, implied_speed_kmh, amount_vs_typical
FROM fraud_alerts
ORDER BY amount_paise DESC
LIMIT 10;

-- Q3: What does the MODEL add? High-scoring payments that NO rule flagged.
SELECT f.txn_id, f.customer_id, f.merchant_category,
       f.amount_paise / 100            AS rupees,
       ROUND(s.fraud_score, 3)         AS model_score,
       f.is_new_device, f.city_changed, f.payments_last_10min, f.amount_vs_typical
FROM ml_fraud_scores s
JOIN int_payment_features f USING (txn_id)
WHERE s.is_test_period
  AND f.txn_id NOT IN (SELECT txn_id FROM fraud_alerts)
ORDER BY s.fraud_score DESC
LIMIT 10;

-- Q4: Are some customers alerted again and again? (maybe a stolen account, maybe a bad rule)
SELECT customer_id, COUNT(*) AS alerts, STRING_AGG(DISTINCT reasons, ' | ') AS why
FROM fraud_alerts
GROUP BY customer_id
HAVING COUNT(*) >= 3
ORDER BY alerts DESC
LIMIT 10;

-- Q5 (YOUR TURN): At what hour of the day are alerts most common? Count alerts per
-- hour and compare with ALL payments per hour (from fct_transactions).
-- Hint: hour(created_at) gives the hour; GROUP BY it in both tables, then JOIN.
