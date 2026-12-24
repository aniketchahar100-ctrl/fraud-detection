-- One row per day: the numbers a payments team checks every morning.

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
)

select
    payment_date,
    dayname(payment_date)                                           as day_of_week,
    total_payments,
    successful_payments,
    failed_payments,
    round(100.0 * successful_payments / total_payments, 2)          as success_rate_pct,
    round(100.0 * upi_successful / nullif(upi_payments, 0), 2)      as upi_success_rate_pct,
    round(100.0 * card_successful / nullif(card_payments, 0), 2)    as card_success_rate_pct,
    value_paise,
    cast(value_paise * 0.01 as decimal(18, 2))                      as value_rupees,
    cast(median_ticket_paise * 0.01 as decimal(18, 2))              as median_ticket_rupees,
    active_customers,

    -- WINDOW FUNCTION: compare each day with the day before it
    lag(total_payments) over (order by payment_date)                as prev_day_payments,
    round(100.0 * (total_payments - lag(total_payments) over (order by payment_date))
          / lag(total_payments) over (order by payment_date), 1)   as payments_change_pct

from daily
order by payment_date
