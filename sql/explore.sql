-- Warm-up queries on the raw tables.
-- Run from zsh:   duckdb data/payments.duckdb < sql/explore.sql

-- Q1: Which hours of the day have the most payments?
SELECT HOUR(created_at) AS hour, COUNT(*) AS payments
FROM raw_payments
GROUP BY hour
ORDER BY payments DESC
LIMIT 5;

-- Q2: Total rupees of SUCCESSFUL payments per merchant category, biggest first.
SELECT m.merchant_category,
       COUNT(*)                    AS payments,
       SUM(p.amount_paise) / 100   AS total_rupees
FROM raw_payments p
JOIN raw_merchants m USING (merchant_id)
WHERE p.status = 'SUCCESS'
GROUP BY m.merchant_category
ORDER BY total_rupees DESC;

-- Q3: How many rows are in each bank file?
SELECT filename, COUNT(*) AS rows_in_file
FROM raw_bank_settlement
GROUP BY filename
ORDER BY filename;

