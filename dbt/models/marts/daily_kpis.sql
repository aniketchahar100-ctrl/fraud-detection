-- One row per day: the numbers a payments team checks every morning.
-- Refunds and chargebacks are counted on the day they HAPPENED (not the day of
-- the original payment), because that is when the money actually went back.

with daily as (
    select
        payment_date,
        count(*)                                                    as total_payments,
        count(*) filter (where is_success)                          as successful_payments,
        count(*) filter (where not is_success)                      as failed_payments,
        count(*) filter (where payment_method = 'UPI')              as upi_payments,
        count(*) filter (where payment_method = 'UPI' and is_success) as upi_successful,
        count(*) filter (where payment_method = 'CARD')             as card_payments,
        count(*) filter (where payment_method = 'CARD' and is_success) as card_successful,
        sum(amount_paise) filter (where is_success)                 as value_paise,
        median(amount_paise) filter (where is_success)              as median_ticket_paise,
        count(distinct customer_id)                                 as active_customers
    from {{ ref('fct_transactions') }}
    group by payment_date
),

-- Squash each to one row per day FIRST, so the joins below can't multiply rows.
daily_refunds as (
    select refund_date as day, count(*) as refunds, sum(amount_paise) as refunds_paise
    from {{ ref('stg_refunds') }}
    where status = 'SUCCESS'
    group by refund_date
),

daily_chargebacks as (
    select
        chargeback_date                             as day,
        count(*)                                    as chargebacks,
        sum(amount_paise)                           as chargebacks_paise,
        count(*) filter (where is_fraud_claim)      as fraud_chargebacks
    from {{ ref('stg_chargebacks') }}
    group by chargeback_date
)

select
    d.payment_date,
    dayname(d.payment_date)                                         as day_of_week,
    d.total_payments,
    d.successful_payments,
    d.failed_payments,
    round(100.0 * d.successful_payments / d.total_payments, 2)      as success_rate_pct,
    -- the counts behind each rate too: a rate over several days must be re-computed
    -- from counts, never averaged (a quiet day would weigh as much as Diwali)
    d.upi_payments,
    d.upi_successful,
    d.card_payments,
    d.card_successful,
    round(100.0 * d.upi_successful / nullif(d.upi_payments, 0), 2)  as upi_success_rate_pct,
    round(100.0 * d.card_successful / nullif(d.card_payments, 0), 2) as card_success_rate_pct,
    d.value_paise,
    cast(d.value_paise * 0.01 as decimal(18, 2))                    as value_rupees,
    cast(d.median_ticket_paise * 0.01 as decimal(18, 2))            as median_ticket_rupees,
    d.active_customers,

    -- money going back out (0 on a day with none, not NULL)
    coalesce(r.refunds, 0)                                          as refunds,
    coalesce(r.refunds_paise, 0)                                    as refunds_paise,
    coalesce(c.chargebacks, 0)                                      as chargebacks,
    coalesce(c.chargebacks_paise, 0)                                as chargebacks_paise,
    coalesce(c.fraud_chargebacks, 0)                                as fraud_chargebacks,

    -- WINDOW FUNCTION: compare each day with the day before it
    lag(d.total_payments) over (order by d.payment_date)            as prev_day_payments,
    round(100.0 * (d.total_payments - lag(d.total_payments) over (order by d.payment_date))
          / lag(d.total_payments) over (order by d.payment_date), 1) as payments_change_pct

from daily d
left join daily_refunds r     on d.payment_date = r.day
left join daily_chargebacks c on d.payment_date = c.day
order by d.payment_date
