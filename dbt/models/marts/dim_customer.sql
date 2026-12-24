-- DIMENSION table: one row per customer, with a simple activity segment.
-- Segments use payments PER WEEK, so they mean the same thing whether the
-- data covers 1 week or 90 days (a raw count like "10+ payments" would not).

with activity as (
    select
        customer_id,
        count(*)                                          as total_payments,
        sum(amount_paise) filter (where is_success)       as total_spent_paise,
        min(created_at)                                   as first_payment_at,
        max(created_at)                                   as last_payment_at
    from {{ ref('fct_transactions') }}
    group by customer_id
),

period as (                                               -- how many weeks the data covers
    select (max(payment_date) - min(payment_date) + 1) / 7.0 as weeks
    from {{ ref('fct_transactions') }}
)

select
    c.customer_id,
    c.customer_name,
    c.home_city,
    c.bank,
    c.usual_payment_method,
    c.usual_device_id,
    coalesce(a.total_payments, 0)                         as total_payments,
    coalesce(a.total_spent_paise, 0)                      as total_spent_paise,
    round(coalesce(a.total_payments, 0) / p.weeks, 2)     as payments_per_week,
    a.first_payment_at,
    a.last_payment_at,
    case
        when coalesce(a.total_payments, 0) = 0  then 'inactive'
        when a.total_payments / p.weeks >= 3    then 'heavy'
        when a.total_payments / p.weeks >= 1    then 'regular'
        else                                         'light'
    end                                                   as activity_segment
from {{ ref('stg_customers') }} c
left join activity a on c.customer_id = a.customer_id
cross join period p
