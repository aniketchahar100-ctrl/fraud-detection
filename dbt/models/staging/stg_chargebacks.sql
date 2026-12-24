-- One clean row per chargeback (a customer's dispute), from our own records.

select
    chargeback_id,
    txn_id,                                                     -- the disputed payment
    rrn,                                                        -- the ORIGINAL payment's RRN
    raised_at,
    cast(raised_at as date)                     as chargeback_date,
    amount_paise,                                               -- always the full payment amount
    cast(amount_paise * 0.01 as decimal(18, 2)) as amount_rupees,
    reason,
    reason = 'FRAUD'                            as is_fraud_claim   -- true even for "friendly fraud"
from {{ source('raw', 'raw_chargebacks') }}
