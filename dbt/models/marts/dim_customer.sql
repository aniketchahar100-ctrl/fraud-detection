-- DIMENSION table: one row per customer, with a simple activity segment.

with activity as (
    select
        customer_id,
        count(*)                                          as total_payments,
        sum(amount_paise) filter (where is_success)       as total_spent_paise,
        min(created_at)                                   as first_payment_at,
        max(created_at)                                   as last_payment_at
    from {{ ref('fct_transactions') }}
    group by customer_id
)

select
    c.customer_id,
    c.customer_name,
    c.home_city,
    c.bank,
    c.usual_payment_method,
    c.usual_device_id,
    coalesce(a.total_payments, 0)          as total_payments,
    coalesce(a.total_spent_paise, 0)       as total_spent_paise,
    a.first_payment_at,
    a.last_payment_at,
    case
        when coalesce(a.total_payments, 0) = 0  then 'inactive'
        when a.total_payments >= 10             then 'heavy'
        when a.total_payments >= 3              then 'regular'
        else                                         'light'
    end                                    as activity_segment
from {{ ref('stg_customers') }} c
left join activity a on c.customer_id = a.customer_id
