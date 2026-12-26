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

-- Q5: The 5 biggest STATUS_MISMATCH breaks: customers charged for a payment we told
-- them FAILED. Each one is a customer who must get their money back.
SELECT rrn,                                  -- the bank's reference: what you quote to the bank
       txn_id,                               -- our reference: what you look up in our system
       merchant_id,
       break_value_paise / 100 AS rupees     -- money is stored in paise (whole numbers): / 100 for rupees
FROM recon_breaks                            -- the work queue: only rows that need action
WHERE recon_status = 'STATUS_MISMATCH'       -- "charged, but we said failed"
ORDER BY break_value_paise DESC              -- biggest money first
LIMIT 5;

-- Q6: Which of those customers must be refunded TODAY? RBI's deadline is T+5 (T = the
-- payment date); these were found with 1 day or less left, so they jump the queue.
SELECT c.flagged_on,                         -- the morning daily recon found it
       c.rbi_deadline,                       -- refund by this date, or owe ₹100 a day
       c.rrn,
       m.merchant_name,                      -- from the merchant table: a readable name, not M089
       c.amount_paise / 100 AS rupees
FROM recon_refund_clock c                    -- one row per payment per recon schedule
JOIN dim_merchant m USING (merchant_id)      -- USING: both tables call the key merchant_id
WHERE c.cadence = 'Daily'                    -- the schedule this pipeline actually runs
  AND c.days_left_when_flagged <= 1
ORDER BY c.flagged_on DESC, c.amount_paise DESC   -- newest morning first, then biggest refund
LIMIT 10;
