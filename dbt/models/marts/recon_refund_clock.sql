-- RBI REFUND CLOCK: does reconciliation find "charged, but we said failed" payments early
-- enough to refund the customer before RBI's deadline?
--
-- The rule (RBI circular DPSS.CO.PD No.629/02.01.014/2019-20, 20 Sep 2019): when a customer is
-- debited for a UPI payment to a merchant that FAILED, the money must be back with them by
-- T+5 calendar days (T = the payment date). After that they are owed ₹100 for every day of
-- delay, credited without having to complain.
--
-- We only find out about these payments when a bank settlement file pays us for a payment we
-- marked FAILED (recon_status STATUS_MISMATCH). So HOW OFTEN recon runs decides how much of the
-- 5 days is left to refund. One row per payment per schedule in the recon_schedules seed:
-- daily (what this pipeline does) and two cheaper what-ifs, twice a week and weekly.

with charged_but_failed as (
    select
        r.txn_id,
        r.rrn,
        r.merchant_id,
        p.payment_date,
        p.amount_paise,                              -- what the customer was debited
        r.first_settlement_date as bank_file_date    -- the first bank file that shows the money
    from {{ ref('recon_breaks') }} r
    join {{ ref('stg_payments') }} p using (txn_id)
    where r.recon_status = 'STATUS_MISMATCH'
      and r.channel = 'UPI'                          -- the rule quoted above is UPI's; cards differ
),

-- every date each schedule runs on, from the first bank file to two weeks after the last
run_dates as (
    select s.cadence, s.cadence_order, d.run_date
    from (
        select cast(unnest(generate_series(
                   cast(min(bank_file_date) as timestamp),
                   cast(max(bank_file_date) as timestamp) + interval 14 day,
                   interval 1 day)) as date) as run_date
        from charged_but_failed
    ) d
    join {{ ref('recon_schedules') }} s
      on isodow(d.run_date) = s.run_isodow
),

-- the first scheduled run that can see the bank file flags the payment
flagged as (
    select
        c.txn_id, c.rrn, c.merchant_id, c.payment_date, c.amount_paise, c.bank_file_date,
        r.cadence, r.cadence_order,
        min(r.run_date) as flagged_on
    from charged_but_failed c
    join run_dates r
      on r.run_date >= c.bank_file_date + {{ var('bank_file_pickup_days') }}
     and r.run_date <  c.bank_file_date + {{ var('bank_file_pickup_days') }} + 7
    group by all
),

clock as (
    select
        *,
        flagged_on + {{ var('refund_turnaround_days') }}       as refunded_on,
        payment_date + {{ var('rbi_refund_deadline_days') }}   as rbi_deadline
    from flagged
)

select
    txn_id || ':' || cadence                                  as clock_key,
    txn_id,
    rrn,
    merchant_id,
    cadence,
    cadence_order,
    amount_paise,
    payment_date,
    bank_file_date,
    flagged_on,
    refunded_on,
    rbi_deadline,
    date_diff('day', flagged_on, rbi_deadline)                as days_left_when_flagged,  -- can be negative
    greatest(0, date_diff('day', rbi_deadline, refunded_on))  as days_past_deadline,
    greatest(0, date_diff('day', rbi_deadline, refunded_on))
        * {{ var('rbi_compensation_paise_per_day') }}         as compensation_paise
from clock
