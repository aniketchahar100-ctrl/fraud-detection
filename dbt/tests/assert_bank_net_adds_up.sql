-- A "singular" test: a query that returns the BAD rows.
-- 0 rows back = pass. Any row back = fail, and dbt shows how many.

select rrn, gross_paise, mdr_paise, gst_paise, net_paise
from {{ ref('stg_bank_settlement') }}
where net_paise <> gross_paise - mdr_paise - gst_paise
