-- A SALE pays us money (positive). A REFUND or CHARGEBACK takes money back (negative).
-- A zero line means nothing happened, and fees can never be negative.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE (TXN_TYPE = 'SALE'                     AND TRY_CAST(GROSS_AMT AS DECIMAL(18, 2)) <= 0)
   OR (TXN_TYPE IN ('REFUND', 'CHARGEBACK')  AND TRY_CAST(GROSS_AMT AS DECIMAL(18, 2)) >= 0)
   OR TRY_CAST(MDR_AMT AS DECIMAL(18, 2)) < 0
   OR TRY_CAST(GST_AMT AS DECIMAL(18, 2)) < 0;
