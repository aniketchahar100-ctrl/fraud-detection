-- Every amount must be a readable number like "978.76".
-- TRY_CAST gives NULL instead of crashing when the text isn't a number.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE TRY_CAST(GROSS_AMT AS DECIMAL(18, 2)) IS NULL
   OR TRY_CAST(MDR_AMT   AS DECIMAL(18, 2)) IS NULL
   OR TRY_CAST(GST_AMT   AS DECIMAL(18, 2)) IS NULL
   OR TRY_CAST(NET_AMT   AS DECIMAL(18, 2)) IS NULL;
