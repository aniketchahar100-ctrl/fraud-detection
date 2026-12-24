-- DIMENSION table: one row per merchant, with who they are and how busy they were.

with activity as (
    select
        merchant_id,
        count(*)                                          as total_payments,
        count(*) filter (where is_success)                as successful_payments,
        sum(amount_paise) filter (where is_success)       as total_value_paise,
        min(created_at)                                   as first_payment_at,
        max(created_at)                                   as last_payment_at
    from {{ ref('fct_transactions') }}
    group by merchant_id
)

select
    m.merchant_id,
    m.merchant_name,
    m.merchant_category,
    m.merchant_city,
    coalesce(a.total_payments, 0)          as total_payments,       -- 0 if never paid
    coalesce(a.successful_payments, 0)     as successful_payments,
    coalesce(a.total_value_paise, 0)       as total_value_paise,
    a.first_payment_at,
    a.last_payment_at
from {{ ref('stg_merchants') }} m
left join activity a on m.merchant_id = a.merchant_id
