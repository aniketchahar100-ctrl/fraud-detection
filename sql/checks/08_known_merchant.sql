-- Every merchant in the bank's file must be a shop we actually have.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE TRIM(MERCHANT_ID) NOT IN (SELECT merchant_id FROM raw_merchants);
