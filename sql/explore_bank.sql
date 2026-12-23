-- Questions about the BANK side, now possible because staging gives us
-- real dates and whole-paise numbers.
-- Run from zsh:   duckdb data/payments.duckdb < sql/explore_bank.sql

-- Q1: How much did the bank pay us each day, and how much did it keep as fees?
SELECT settlement_date,
       COUNT(*)                                        AS payments,
       SUM(gross_paise) / 100                          AS gross_rupees,
       SUM(mdr_paise + gst_paise) / 100                AS fees_rupees,
       SUM(net_paise) / 100                            AS net_rupees
FROM stg_bank_settlement
GROUP BY settlement_date
ORDER BY settlement_date;

-- Q2: What does each payment method really cost us in fees?
SELECT channel,
       COUNT(*)                                                         AS payments,
       SUM(mdr_paise + gst_paise) / 100                                 AS fees_rupees,
       ROUND(100.0 * SUM(mdr_paise + gst_paise) / SUM(gross_paise), 2)  AS fee_pct_of_gross
FROM stg_bank_settlement
GROUP BY channel;

-- Q3: How many days after the payment did the money arrive?
SELECT channel,
       date_diff('day', CAST(txn_datetime AS DATE), settlement_date)    AS days_to_settle,
       COUNT(*)                                                         AS payments
FROM stg_bank_settlement
GROUP BY channel, days_to_settle
ORDER BY channel, days_to_settle;

-- Q4: First recon clue: does any payment (RRN) appear more than once in the bank's files?
SELECT rrn, COUNT(*) AS times_in_bank_file, SUM(net_paise) / 100 AS total_paid_rupees
FROM stg_bank_settlement
GROUP BY rrn
HAVING COUNT(*) > 1
ORDER BY total_paid_rupees DESC
LIMIT 5;
