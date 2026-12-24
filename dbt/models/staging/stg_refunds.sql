-- One clean row per refund (money the merchant gave back), from our own records.

select
    refund_id,
    txn_id,                                                     -- the payment being refunded
    rrn,                                                        -- the refund's OWN RRN
    created_at                                  as refunded_at,
    cast(created_at as date)                    as refund_date,
    amount_paise,                                               -- positive: how much went back
    cast(amount_paise * 0.01 as decimal(18, 2)) as amount_rupees,
    is_partial,
    status
from {{ source('raw', 'raw_refunds') }}
