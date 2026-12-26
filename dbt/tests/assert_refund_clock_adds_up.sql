-- The RBI refund clock must be internally consistent. Any row returned is a bug.
--   1. every UPI "charged, but we said failed" payment appears once per recon schedule
--   2. recon flags a payment only after its bank file exists
--   3. the refund lands refund_turnaround_days after the flag
--   4. compensation is exactly ₹100 per day past the deadline, never negative
--   5. running recon less often never flags a payment EARLIER than running it daily

with clock as (select * from {{ ref('recon_refund_clock') }}),

expected_rows as (
    select count(*) * (select count(distinct cadence) from {{ ref('recon_schedules') }}) as n
    from {{ ref('recon_breaks') }}
    where recon_status = 'STATUS_MISMATCH' and channel = 'UPI'
),

daily as (select txn_id, flagged_on from clock where cadence = 'Daily')

select 'row count' as problem, null as clock_key
from expected_rows where n <> (select count(*) from clock)

union all
select 'flagged before the bank file', clock_key from clock where flagged_on <= bank_file_date

union all
select 'refund date', clock_key from clock
where refunded_on <> flagged_on + {{ var('refund_turnaround_days') }}

union all
select 'compensation', clock_key from clock
where compensation_paise < 0
   or compensation_paise <> days_past_deadline * {{ var('rbi_compensation_paise_per_day') }}

union all
select 'less often flagged earlier', c.clock_key
from clock c join daily d using (txn_id)
where c.flagged_on < d.flagged_on
