-- Every line must be one of the three kinds of money movement we know how to handle.
-- A new kind (say 'REVERSAL') must stop the load until we decide what it means.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE TXN_TYPE IS NULL
   OR TXN_TYPE NOT IN ('SALE', 'REFUND', 'CHARGEBACK');
