-- What the bank SHOULD do for every money movement in OUR records, worked out
-- from our data plus the bank's published rules (seeds: fee_rate_card, bank_holidays).
-- One row per (txn_type, rrn):
--   SALE        a successful payment: the bank pays us the amount minus its fee
--   REFUND      the bank takes the refunded amount back (negative), no fee
--   CHARGEBACK  the bank takes the disputed amount back (negative), no fee

with rates as (
    select * from {{ ref('fee_rate_card') }}
),

calendar as (
    select * from {{ ref('int_banking_calendar') }}
),

sales as (
    select
        'SALE'                                              as txn_type,
        p.rrn,
        p.txn_id,
        p.merchant_id,
        p.payment_method                                    as channel,
        p.payment_date                                      as event_date,
        p.amount_paise                                      as expected_gross_paise,
        -- The fee (MDR): free up to a limit, then a % of the amount, never above the cap.
        -- floor(x + 0.5) = round half UP to the paisa, the same way the bank rounds.
        case
            when p.amount_paise <= r.free_up_to_paise then 0
            else cast(floor(least(p.amount_paise * r.mdr_rate,
                                  coalesce(r.mdr_cap_paise, p.amount_paise)) + 0.5) as bigint)
        end                                                 as expected_mdr_paise,
        r.gst_rate,
        r.settlement_lag_days                               as lag_days
    from {{ ref('stg_payments') }} p
    join rates r on p.payment_method = r.channel
    where p.is_success
),

sales_with_gst as (
    select
        * exclude (gst_rate),
        cast(floor(expected_mdr_paise * gst_rate + 0.5) as bigint) as expected_gst_paise   -- 18% tax on the fee
    from sales
),

refunds as (
    select
        'REFUND'                                            as txn_type,
        r.rrn,                                              -- the refund's OWN RRN
        r.txn_id,
        p.merchant_id,
        p.payment_method                                    as channel,
        r.refund_date                                       as event_date,
        -r.amount_paise                                     as expected_gross_paise,
        0                                                   as expected_mdr_paise,
        rt.settlement_lag_days                              as lag_days,
        0                                                   as expected_gst_paise
    from {{ ref('stg_refunds') }} r
    join {{ ref('stg_payments') }} p on r.txn_id = p.txn_id
    join rates rt on p.payment_method = rt.channel
    where r.status = 'SUCCESS'
),

chargebacks as (
    select
        'CHARGEBACK'                                        as txn_type,
        c.rrn,                                              -- the ORIGINAL payment's RRN
        c.txn_id,
        p.merchant_id,
        p.payment_method                                    as channel,
        c.chargeback_date                                   as event_date,
        -c.amount_paise                                     as expected_gross_paise,
        0                                                   as expected_mdr_paise,
        {{ var('chargeback_lag_days') }}                    as lag_days,
        0                                                   as expected_gst_paise
    from {{ ref('stg_chargebacks') }} c
    join {{ ref('stg_payments') }} p on c.txn_id = p.txn_id
),

all_lines as (
    select * from sales_with_gst
    union all by name
    select * from refunds
    union all by name
    select * from chargebacks
)

select
    l.txn_type,
    l.rrn,
    l.txn_id,
    l.merchant_id,
    l.channel,
    l.event_date,
    l.lag_days,
    l.expected_gross_paise,
    l.expected_mdr_paise,
    l.expected_gst_paise,
    l.expected_gross_paise - l.expected_mdr_paise - l.expected_gst_paise   as expected_net_paise,
    settle.calendar_date                                                   as expected_settlement_date
from all_lines l
left join calendar ev     on ev.calendar_date = l.event_date
left join calendar settle on settle.banking_day_number = ev.banking_day_number + l.lag_days
                         and settle.is_banking_day
