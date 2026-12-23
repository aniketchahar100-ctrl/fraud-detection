-- The bank's own arithmetic must hold on every row: net = gross - MDR - GST.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE TRY_CAST(GROSS_AMT AS DECIMAL(18, 2))
    - TRY_CAST(MDR_AMT   AS DECIMAL(18, 2))
    - TRY_CAST(GST_AMT   AS DECIMAL(18, 2))
   <> TRY_CAST(NET_AMT   AS DECIMAL(18, 2));
