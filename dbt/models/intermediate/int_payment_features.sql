-- FRAUD FEATURES: one row per payment attempt, describing it the way a fraud analyst would.
-- Both the SQL rules (fraud_alerts) and the ML model (fraud_model.py) use THESE columns,
-- so the two always see exactly the same facts.
--
-- POINT-IN-TIME RULE: every feature uses only what was known at the moment of the
-- payment (earlier payments), never anything later. A fraud check runs live, before
-- the future exists; using it in training would make the model look better than it can be.

with payments as (
    select
        p.txn_id,
        p.customer_id,
        p.created_at,
        p.payment_date,
        p.payment_hour,
        p.payment_method,
        p.amount_paise,
        p.is_success,
        p.device_id,
        p.payment_city,
        m.merchant_category,
        c.home_city
    from {{ ref('stg_payments') }} p
    left join {{ ref('stg_merchants') }} m on p.merchant_id = m.merchant_id
    left join {{ ref('stg_customers') }} c on p.customer_id = c.customer_id
),

history as (
    select
        *,
        -- how much history this customer has (payments BEFORE this one)
        count(*) over earlier                                                as prior_payments,
        count(case when is_success then 1 end) over earlier                  as prior_successful,
        -- their typical spend: median of their earlier SUCCESSFUL payments
        median(case when is_success then amount_paise end) over earlier      as typical_amount_paise,
        -- velocity: how many other payments in the last 10 minutes / 24 hours
        count(*) over (partition by customer_id order by created_at
                       range between interval 10 minute preceding and current row) - 1  as payments_last_10min,
        count(*) over (partition by customer_id order by created_at
                       range between interval 24 hour preceding and current row) - 1    as payments_last_24h,
        -- their previous payment: when and where
        lag(created_at)   over in_order                                      as prev_created_at,
        lag(payment_city) over in_order                                      as prev_city,
        -- is this the first time we see this device for this customer?
        row_number() over (partition by customer_id, device_id order by created_at, txn_id) = 1
                                                                             as is_first_use_of_device
    from payments
    window
        in_order as (partition by customer_id order by created_at, txn_id),
        earlier  as (partition by customer_id order by created_at, txn_id
                     rows between unbounded preceding and 1 preceding)
)

select
    h.txn_id,
    h.customer_id,
    h.created_at,
    h.payment_date,
    h.payment_method,
    h.merchant_category,
    h.amount_paise,
    h.is_success,
    h.prior_payments,

    -- AMOUNT: how unusual is this amount for THIS customer? (needs 3+ earlier payments)
    h.typical_amount_paise,
    case when h.prior_successful >= 3
         then round(h.amount_paise / h.typical_amount_paise, 2)
    end                                                                     as amount_vs_typical,

    -- VELOCITY
    h.payments_last_10min,
    h.payments_last_24h,

    -- DEVICE: a device never seen before for a customer WITH history (a first-ever payment isn't "new")
    h.is_first_use_of_device and h.prior_payments > 0                       as is_new_device,

    -- LOCATION
    h.payment_city <> h.home_city                                           as is_away_from_home,
    h.prev_city is not null and h.payment_city <> h.prev_city               as city_changed,
    round(date_diff('second', h.prev_created_at, h.created_at) / 60.0, 1)   as minutes_since_prev,
    coalesce(d.distance_km, 0)                                              as km_from_prev,
    -- the speed you'd need to have travelled: km / hours (at least 1 minute, to avoid / 0)
    case when h.prev_city is not null and h.payment_city <> h.prev_city
         then round(d.distance_km
                    / greatest(date_diff('second', h.prev_created_at, h.created_at) / 3600.0, 1 / 60.0), 0)
    end                                                                     as implied_speed_kmh,

    -- CONTEXT
    h.payment_hour,
    h.payment_hour < 6                                                      as is_night,
    h.merchant_category in ('{{ var("high_risk_categories") | join("', '") }}')  as is_high_risk_category

from history h
left join {{ ref('int_city_distances') }} d
    on d.from_city = h.prev_city and d.to_city = h.payment_city
