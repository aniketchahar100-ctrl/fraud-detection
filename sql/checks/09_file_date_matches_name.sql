-- SETTLEMENT_20261203.csv must only contain rows settled on 03-12-2026.
-- Catches the bank sending the wrong day's file under today's name.
SELECT COUNT(*) AS bad_rows
FROM incoming
WHERE try_strptime(SETTLEMENT_DATE, '%d-%m-%Y')::DATE
   <> strptime(regexp_extract(filename, 'SETTLEMENT_(\d{8})', 1), '%Y%m%d')::DATE;
