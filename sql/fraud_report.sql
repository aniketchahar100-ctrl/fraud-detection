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

-- Q5: At what hour of the day are alerts most common, compared with ALL payments?
-- Raw counts mislead: 8 pm has the most alerts only because it has the most payments.
-- So divide: alerts per 100 payments in that hour.
WITH alerts_by_hour AS (                     -- WITH = a named step, read top to bottom
    SELECT hour(created_at) AS hour, COUNT(*) AS alerts
    FROM fraud_alerts
    GROUP BY hour(created_at)
),
payments_by_hour AS (
    SELECT hour(created_at) AS hour, COUNT(*) AS payments
    FROM fct_transactions
    GROUP BY hour(created_at)
)
SELECT p.hour,
       p.payments,
       COALESCE(a.alerts, 0)                                AS alerts,  -- an hour with no alerts: 0, not NULL
       ROUND(100.0 * COALESCE(a.alerts, 0) / p.payments, 2) AS alerts_per_100_payments  -- 100.0 forces decimals
FROM payments_by_hour p
LEFT JOIN alerts_by_hour a USING (hour)      -- LEFT: keep every hour, even one with no alerts
ORDER BY alerts_per_100_payments DESC;
-- Read with care: the night hours have 1,000-5,600 payments each, so a handful of alerts
-- moves their rate a lot. Compare with the overall rate: 6,223 alerts / 517,425 = 1.20.
