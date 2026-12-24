-- FACT table: one row per payment attempt, with everything you'd want to
-- filter or group by already joined in. Dashboards and analysis start here.

with payments as (
    select * from {{ ref('stg_payments') }}
),

merchants as (
    select * from {{ ref('stg_merchants') }}
),

customers as (
    select * from {{ ref('stg_customers') }}
)

select
    -- what and when
    p.txn_id,
    p.rrn,
    p.created_at,
    p.payment_date,
    p.payment_hour,
    dayname(p.payment_date)                         as day_of_week,
    dayofweek(p.payment_date) in (0, 6)             as is_weekend,      -- 0 = Sunday, 6 = Saturday

    -- who paid whom
    p.customer_id,
    c.home_city                                     as customer_home_city,
    c.bank                                          as customer_bank,
    p.merchant_id,
    m.merchant_category,
    m.merchant_city,

    -- how much, how, and did it work
    p.payment_method,
    p.amount_paise,
    p.amount_rupees,
    p.status,
    p.is_success,
    p.failure_reason,

    -- context we'll need for fraud detection later (Phase 5)
    p.device_id,
    p.payment_city,
    p.device_id <> c.usual_device_id                as is_unusual_device,
    p.payment_city <> c.home_city                   as is_away_from_home

from payments p
left join merchants m on p.merchant_id = m.merchant_id
left join customers c on p.customer_id = c.customer_id
