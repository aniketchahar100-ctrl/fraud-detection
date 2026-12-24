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
),

-- Squash refunds to ONE row per payment BEFORE joining. A payment refunded in two
-- parts would otherwise appear twice in the fact table ("fan-out") and double its amount.
refunds as (
    select
        txn_id,
        count(*)                                    as refund_count,
        sum(amount_paise)                           as refunded_paise,
        min(refunded_at)                            as first_refunded_at
    from {{ ref('stg_refunds') }}
    where status = 'SUCCESS'
    group by txn_id
),

-- Already one per payment (tested as unique in staging), so a plain join is safe.
chargebacks as (
    select txn_id, raised_at, amount_paise, reason
    from {{ ref('stg_chargebacks') }}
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

    -- what happened AFTER the payment
    r.txn_id is not null                            as is_refunded,
    coalesce(r.refunded_paise, 0)                   as refunded_paise,
    r.first_refunded_at                             as refunded_at,
    cb.txn_id is not null                           as has_chargeback,
    cb.reason                                       as chargeback_reason,
    cb.raised_at                                    as chargeback_raised_at,
    -- what the merchant really kept (before fees): failed = nothing, minus anything given back
    case when p.is_success
         then p.amount_paise - coalesce(r.refunded_paise, 0) - coalesce(cb.amount_paise, 0)
         else 0
    end                                             as kept_paise,

    -- context we'll need for fraud detection later (Phase 5)
    p.device_id,
    p.payment_city,
    p.device_id <> c.usual_device_id                as is_unusual_device,
    p.payment_city <> c.home_city                   as is_away_from_home

from payments p
left join merchants m    on p.merchant_id = m.merchant_id
left join customers c    on p.customer_id = c.customer_id
left join refunds r      on p.txn_id = r.txn_id
left join chargebacks cb on p.txn_id = cb.txn_id
