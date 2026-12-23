-- The file must contain at least one payment.
SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END AS bad_rows
FROM incoming;
