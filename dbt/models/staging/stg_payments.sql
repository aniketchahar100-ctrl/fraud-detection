-- One clean row per payment attempt (our own records), with handy extra columns.

select
    txn_id,
    rrn,
    created_at,
    cast(created_at as date)                    as payment_date,
    hour(created_at)                            as payment_hour,
    customer_id,
    merchant_id,
    payment_method,
    amount_paise,                                               -- do all maths in paise
    cast(amount_paise * 0.01 as decimal(18, 2)) as amount_rupees,   -- exact (dividing would give a float)
    status,
    status = 'SUCCESS'                          as is_success,      -- true / false
    failure_reason,
    device_id,
    city                                        as payment_city
from {{ source('raw', 'raw_payments') }}
