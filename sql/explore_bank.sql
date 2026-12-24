-- Questions about the BANK side, now possible because staging gives us
-- real dates and whole-paise numbers.
-- Run from zsh:   duckdb data/payments.duckdb < sql/explore_bank.sql
--
-- Each bank line is a SALE (money in), or a REFUND / CHARGEBACK (money taken
-- back, so negative). Most questions below are about SALES only.

-- Q1: How much did the bank pay us each day (sales in, money back out, fees)?
SELECT settlement_date,
       COUNT(*) FILTER (WHERE txn_type = 'SALE')                     AS sales,
       SUM(gross_paise) FILTER (WHERE txn_type = 'SALE') / 100       AS sales_rupees,
       -SUM(gross_paise) FILTER (WHERE txn_type <> 'SALE') / 100     AS taken_back_rupees,
       SUM(mdr_paise + gst_paise) / 100                              AS fees_rupees,
       SUM(net_paise) / 100                                          AS net_rupees
FROM stg_bank_settlement
GROUP BY settlement_date
ORDER BY settlement_date;

-- Q2: What does each payment method really cost us in fees? (sales only:
--     a negative refund line in the total would make the percentage wrong)
SELECT channel,
       COUNT(*)                                                         AS sales,
       SUM(mdr_paise + gst_paise) / 100                                 AS fees_rupees,
       ROUND(100.0 * SUM(mdr_paise + gst_paise) / SUM(gross_paise), 2)  AS fee_pct_of_gross
FROM stg_bank_settlement
WHERE txn_type = 'SALE'
GROUP BY channel;

-- Q3: How many days after the payment did the money arrive?
SELECT channel,
       date_diff('day', CAST(txn_datetime AS DATE), settlement_date)    AS days_to_settle,
       COUNT(*)                                                         AS sales
FROM stg_bank_settlement
WHERE txn_type = 'SALE'
GROUP BY channel, days_to_settle
ORDER BY channel, days_to_settle;

-- Q4: First recon clue: does any SALE (RRN) appear more than once?
--     Twice and adding up to double = paid twice. Twice and adding up to the
--     right amount = paid in two parts. Phase 4 tells these apart.
SELECT rrn, COUNT(*) AS times_in_bank_file, SUM(net_paise) / 100 AS total_paid_rupees
FROM stg_bank_settlement
WHERE txn_type = 'SALE'
GROUP BY rrn
HAVING COUNT(*) > 1
ORDER BY total_paid_rupees DESC
LIMIT 5;

-- Q5: How much money did the bank take back, and why?
SELECT txn_type,
       COUNT(*)                     AS lines,
       -SUM(gross_paise) / 100      AS rupees_taken_back
FROM stg_bank_settlement
WHERE txn_type <> 'SALE'
GROUP BY txn_type;
