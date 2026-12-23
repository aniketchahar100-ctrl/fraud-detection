-- Every row needs a 12-digit RRN, or it can never be matched to our records.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE RRN IS NULL OR NOT regexp_full_match(TRIM(RRN), '\d{12}');
