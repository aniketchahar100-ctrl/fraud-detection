-- A payment can't be zero or negative, and fees can't be negative.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE TRY_CAST(GROSS_AMT AS DECIMAL(18, 2)) <= 0
   OR TRY_CAST(MDR_AMT   AS DECIMAL(18, 2)) < 0
   OR TRY_CAST(GST_AMT   AS DECIMAL(18, 2)) < 0;
