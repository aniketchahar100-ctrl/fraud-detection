-- Reconciliation report: the questions a payments ops lead asks every morning.
-- Run from zsh:   duckdb data/payments.duckdb < sql/recon_report.sql
-- (after `make transform`, which builds recon_results and recon_breaks)

-- Q1: How healthy is reconciliation overall? Share of lines that matched, by type.
SELECT txn_type,
       COUNT(*)                                                     AS lines,
       COUNT(*) FILTER (WHERE recon_status = 'MATCHED')             AS matched,
       COUNT(*) FILTER (WHERE is_break)                             AS breaks,
       ROUND(100.0 * COUNT(*) FILTER (WHERE recon_status = 'MATCHED') / COUNT(*), 2) AS match_rate_pct
FROM recon_results
GROUP BY txn_type
ORDER BY lines DESC;

-- Q2: What kinds of breaks, and how much money is at stake in each?
SELECT recon_status,
       money_direction,
       COUNT(*)                         AS breaks,
       SUM(break_value_paise) / 100     AS rupees_at_stake,
       ANY_VALUE(suggested_action)      AS what_to_do
FROM recon_breaks
GROUP BY recon_status, money_direction
ORDER BY rupees_at_stake DESC;

-- Q3: Which merchants have the most money stuck in breaks? (who to call first)
SELECT b.merchant_id,
       m.merchant_name,
       m.merchant_category,
       COUNT(*)                         AS breaks,
       SUM(b.break_value_paise) / 100   AS rupees_at_stake
FROM recon_breaks b
JOIN dim_merchant m USING (merchant_id)
GROUP BY ALL
ORDER BY rupees_at_stake DESC
LIMIT 10;

-- Q4: Is the bank getting worse? Breaks per week, by type.
SELECT date_trunc('week', expected_settlement_date)::DATE AS week_starting,
       COUNT(*) FILTER (WHERE recon_status = 'MISSING')         AS missing,
       COUNT(*) FILTER (WHERE recon_status = 'LATE')            AS late,
       COUNT(*) FILTER (WHERE recon_status = 'AMOUNT_MISMATCH') AS wrong_amount,
       COUNT(*) FILTER (WHERE recon_status = 'DUPLICATE')       AS duplicate
FROM recon_breaks
WHERE txn_type = 'SALE' AND expected_settlement_date IS NOT NULL
GROUP BY week_starting
ORDER BY week_starting;

-- Q5 (YOUR TURN): The 5 biggest STATUS_MISMATCH breaks: customers charged for a
-- payment we told them FAILED. Show rrn, txn_id, merchant_id and the rupees.
-- Hint: filter recon_breaks on recon_status, order by break_value_paise, LIMIT 5.
