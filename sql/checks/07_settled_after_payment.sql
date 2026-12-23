-- Money can't be paid out before the payment happened.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE try_strptime(SETTLEMENT_DATE, '%d-%m-%Y')::DATE
   <= try_strptime(TXN_DATETIME, '%d-%m-%Y %H:%M:%S')::DATE;
