-- POINT-IN-TIME sanity: a customer's very FIRST payment has no history, so it can't
-- have a typical amount, a previous city, a "new" device or earlier payments. If any
-- of these show up, a window function is looking at later rows (seeing the future).

with first_payments as (
    select *,
        row_number() over (partition by customer_id order by created_at, txn_id) as nth
    from {{ ref('int_payment_features') }}
)

select txn_id, prior_payments, typical_amount_paise, amount_vs_typical, is_new_device, city_changed
from first_payments
where nth = 1
  and (prior_payments <> 0
       or typical_amount_paise is not null
       or amount_vs_typical is not null
       or is_new_device
       or city_changed)
