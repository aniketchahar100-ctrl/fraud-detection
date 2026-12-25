-- FRAUD ALERTS from simple, explainable SQL rules. One row per payment that breaks
-- at least one rule; the fraud team reviews these. Thresholds live in dbt_project.yml
-- (vars) because choosing them is a business decision, not a coding one.
--
--   VELOCITY            too many payments in a few minutes (a stolen account being emptied)
--   IMPOSSIBLE_TRAVEL   two cities too far apart for the time between payments
--   NEW_DEVICE          the first payment from a new device is also unusually big
--   UNUSUAL_AMOUNT      far above their usual spend, on easy-to-resell goods

with features as (
    select * from {{ ref('int_payment_features') }}
),

rules as (
    select
        *,
        coalesce(payments_last_10min >= {{ var('velocity_max_in_10min') }}, false)          as rule_velocity,
        coalesce(implied_speed_kmh > {{ var('max_travel_speed_kmh') }}, false)              as rule_impossible_travel,
        coalesce(is_new_device and amount_vs_typical >= {{ var('new_device_amount_ratio') }}, false)
                                                                                            as rule_new_device,
        coalesce(amount_vs_typical >= {{ var('unusual_amount_ratio') }}
                 and amount_paise >= {{ var('unusual_amount_min_paise') }}
                 and is_high_risk_category, false)                                          as rule_unusual_amount
    from features
)

select
    txn_id,
    customer_id,
    created_at,
    payment_date,
    payment_method,
    merchant_category,
    amount_paise,
    is_success,
    rule_velocity,
    rule_impossible_travel,
    rule_new_device,
    rule_unusual_amount,
    rule_velocity::int + rule_impossible_travel::int + rule_new_device::int + rule_unusual_amount::int
                                                                                as rules_hit,
    concat_ws(', ',
        case when rule_velocity          then 'VELOCITY' end,
        case when rule_impossible_travel then 'IMPOSSIBLE_TRAVEL' end,
        case when rule_new_device        then 'NEW_DEVICE' end,
        case when rule_unusual_amount    then 'UNUSUAL_AMOUNT' end)             as reasons,
    -- the evidence, so a reviewer sees WHY without opening anything else
    payments_last_10min,
    implied_speed_kmh,
    amount_vs_typical,
    is_new_device
from rules
where rule_velocity or rule_impossible_travel or rule_new_device or rule_unusual_amount
