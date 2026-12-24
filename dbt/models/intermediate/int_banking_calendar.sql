-- One row per calendar day: are banks open, and a running count of banking days.
-- With that count, "T+2" is simple arithmetic: the settlement day is the banking
-- day whose number is 2 more than the payment day's number.

with bounds as (
    select
        min(payment_date)       as first_day,
        max(payment_date) + 60  as last_day           -- room for T+2, chargebacks and late payments
    from {{ ref('stg_payments') }}
),

days as (
    select unnest(generate_series(first_day, last_day, interval 1 day))::date as calendar_date
    from bounds
),

flagged as (
    select
        d.calendar_date,
        dayname(d.calendar_date)                                as day_name,
        h.holiday_name,
        not (
            dayofweek(d.calendar_date) = 0                      -- Sunday (0 = Sunday in DuckDB)
            or (dayofweek(d.calendar_date) = 6                  -- 2nd or 4th Saturday (RBI rule)
                and (day(d.calendar_date) - 1) // 7 + 1 in (2, 4))
            or h.holiday_date is not null                       -- a bank holiday
        )                                                       as is_banking_day
    from days d
    left join {{ ref('bank_holidays') }} h on d.calendar_date = h.holiday_date
)

select
    calendar_date,
    day_name,
    holiday_name,
    is_banking_day,
    -- WINDOW FUNCTION: running total of open days up to and including this date
    cast(sum(case when is_banking_day then 1 else 0 end) over (order by calendar_date) as integer)
                                                                as banking_day_number
from flagged
