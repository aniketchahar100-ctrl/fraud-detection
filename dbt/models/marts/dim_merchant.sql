-- DIMENSION table: one row per merchant, with who they are and how busy they were.

with activity as (
    select
        merchant_id,
        count(*)                                          as total_payments,
        count(*) filter (where is_success)                as successful_payments,
        sum(amount_paise) filter (where is_success)       as total_value_paise,
        count(*) filter (where is_refunded)               as refunded_payments,
        sum(refunded_paise)                               as refunded_paise,
        count(*) filter (where has_chargeback)            as chargebacks,
        sum(kept_paise)                                   as kept_paise,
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
    coalesce(a.refunded_payments, 0)       as refunded_payments,
    coalesce(a.refunded_paise, 0)          as refunded_paise,
    coalesce(a.chargebacks, 0)             as chargebacks,
    coalesce(a.kept_paise, 0)              as kept_paise,
    -- refund rate: a Fashion shop returning 10% is normal; a Grocery shop doing it is odd
    round(100.0 * a.refunded_payments / nullif(a.successful_payments, 0), 2) as refund_rate_pct,
    a.first_payment_at,
    a.last_payment_at
from {{ ref('stg_merchants') }} m
left join activity a on m.merchant_id = a.merchant_id
