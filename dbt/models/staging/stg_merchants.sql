-- One clean row per merchant.
-- Staging rule: rename and tidy only, no business logic.

select
    merchant_id,
    trim(merchant_name)     as merchant_name,
    merchant_category,
    city                    as merchant_city
from {{ source('raw', 'raw_merchants') }}
