-- The bank's side squashed to ONE row per (txn_type, rrn), however many lines it sent.
-- Two lines for one RRN is exactly what a duplicate, or a payment in two parts, looks like.

with lines as (
    select
        *,
        min(settlement_date) over (partition by txn_type, rrn) as first_date   -- WINDOW: earliest line
    from {{ ref('stg_bank_settlement') }}
)

select
    txn_type,
    rrn,
    any_value(merchant_id)                                      as merchant_id,
    any_value(channel)                                          as channel,
    count(*)                                                    as bank_lines,
    sum(gross_paise)                                            as bank_gross_paise,
    sum(mdr_paise)                                              as bank_mdr_paise,
    sum(gst_paise)                                              as bank_gst_paise,
    sum(net_paise)                                              as bank_net_paise,
    min(settlement_date)                                        as first_settlement_date,
    max(settlement_date)                                        as last_settlement_date,
    sum(net_paise) filter (where settlement_date = first_date)  as first_day_net_paise
from lines
group by txn_type, rrn
