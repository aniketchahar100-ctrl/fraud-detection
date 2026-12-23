-- Every date must follow the bank's DD-MM-YYYY format.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE try_strptime(SETTLEMENT_DATE, '%d-%m-%Y') IS NULL
   OR try_strptime(TXN_DATETIME, '%d-%m-%Y %H:%M:%S') IS NULL;
