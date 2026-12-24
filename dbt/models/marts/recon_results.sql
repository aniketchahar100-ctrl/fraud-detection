-- RECONCILIATION: what we expected vs what the bank actually did.
-- One row per (txn_type, rrn) seen on EITHER side, each with a recon_status:
--
--   MATCHED          right amount, on the right day
--   PENDING          not due yet (its settlement day is after the latest bank file)
--   MISSING          due, but the bank never sent it
--   DUPLICATE        the bank sent it more than once (paid double)
--   PARTIAL          sent in parts that add up to the right amount
--   MULTIPLE_LINES   sent more than once, fitting neither pattern above
--   AMOUNT_MISMATCH  one line, wrong amount (usually a wrong fee)
--   LATE             right amount, but after the day it was due
--   STATUS_MISMATCH  we marked the payment FAILED, but the bank paid it
--   UNKNOWN_RRN      a bank line that matches nothing in our records

with expected as (
    select * from {{ ref('int_expected_settlement') }}
),

bank as (
    select * from {{ ref('int_bank_settlement_by_rrn') }}
),

failed as (
    select rrn, txn_id from {{ ref('stg_payments') }} where not is_success
),

calendar as (
    select * from {{ ref('int_banking_calendar') }}
),

-- "Today" for reconciliation = the date of the latest bank file we have loaded.
as_of as (
    select max(settlement_date) as as_of_date from {{ ref('stg_bank_settlement') }}
),

-- FULL OUTER JOIN: keep rows from BOTH sides, matched or not.
-- A row only we have = the bank never sent it. A row only the bank has = we never expected it.
joined as (
    select
        coalesce(e.txn_type, b.txn_type)            as txn_type,
        coalesce(e.rrn, b.rrn)                      as rrn,
        coalesce(e.txn_id, f.txn_id)                as txn_id,
        coalesce(e.merchant_id, b.merchant_id)      as merchant_id,
        coalesce(e.channel, b.channel)              as channel,
        e.event_date,
        e.expected_settlement_date,
        b.first_settlement_date,
        b.last_settlement_date,
        coalesce(b.bank_lines, 0)                   as bank_lines,
        coalesce(e.expected_gross_paise, 0)         as expected_gross_paise,
        coalesce(e.expected_net_paise, 0)           as expected_net_paise,
        coalesce(b.bank_gross_paise, 0)             as bank_gross_paise,
        coalesce(b.bank_net_paise, 0)               as bank_net_paise,
        b.first_day_net_paise,
        e.rrn is not null                           as we_expected_it,
        b.rrn is not null                           as bank_sent_it,
        f.rrn is not null                           as we_marked_failed,
        a.as_of_date
    from expected e
    full outer join bank b
        on e.txn_type = b.txn_type and e.rrn = b.rrn
    left join failed f
        on b.txn_type = 'SALE' and b.rrn = f.rrn
    cross join as_of a
),

-- The ORDER of the WHEN lines matters: the first one that is true wins.
classified as (
    select
        *,
        case
            when not we_expected_it and we_marked_failed                     then 'STATUS_MISMATCH'
            when not we_expected_it                                          then 'UNKNOWN_RRN'
            when not bank_sent_it
             and expected_settlement_date > coalesce(as_of_date, date '0001-01-01') then 'PENDING'
            when not bank_sent_it                                            then 'MISSING'
            when bank_lines > 1 and bank_gross_paise = expected_gross_paise  then 'PARTIAL'
            when bank_lines > 1
             and bank_gross_paise = bank_lines * expected_gross_paise        then 'DUPLICATE'
            when bank_lines > 1                                              then 'MULTIPLE_LINES'
            when abs(bank_net_paise - expected_net_paise)
                 > {{ var('amount_tolerance_paise') }}                       then 'AMOUNT_MISMATCH'
            when last_settlement_date > expected_settlement_date             then 'LATE'
            else                                                                  'MATCHED'
        end                                                                  as recon_status
    from joined
)

select
    c.txn_type || ':' || c.rrn                                  as recon_key,
    c.txn_type,
    c.rrn,
    c.txn_id,
    c.merchant_id,
    c.channel,
    c.recon_status,
    c.recon_status not in ('MATCHED', 'PENDING')                as is_break,

    -- money (paise). difference > 0: more landed in our account than it should have.
    c.expected_net_paise,
    c.bank_net_paise,
    c.bank_net_paise - c.expected_net_paise                     as difference_paise,
    case c.recon_status
        when 'MATCHED' then 0
        when 'PENDING' then 0
        when 'LATE'    then abs(c.bank_net_paise)                           -- all of it came late
        when 'PARTIAL' then abs(c.bank_net_paise - c.first_day_net_paise)   -- the part that came later
        else abs(c.bank_net_paise - c.expected_net_paise)                   -- the money that is wrong
    end                                                         as break_value_paise,
    case
        when c.recon_status in ('MATCHED', 'PENDING')           then null
        when c.bank_net_paise < c.expected_net_paise            then 'SHORT_PAID'    -- we got too little
        when c.bank_net_paise > c.expected_net_paise            then 'OVER_PAID'     -- we got too much
        else                                                         'TIMING_ONLY'   -- right money, wrong day
    end                                                         as money_direction,

    -- time
    c.event_date,
    c.expected_settlement_date,
    c.first_settlement_date,
    c.last_settlement_date,
    c.bank_lines,
    case when c.recon_status in ('LATE', 'PARTIAL')
         then last_day.banking_day_number - due_day.banking_day_number
    end                                                         as banking_days_late,
    case when c.recon_status = 'MISSING'
         then date_diff('day', c.expected_settlement_date, c.as_of_date)
    end                                                         as days_overdue,
    c.as_of_date,

    -- what an ops analyst should do next
    case
        when c.recon_status = 'MISSING' and c.txn_type = 'SALE'
            then 'Claim the overdue payment from the bank'
        when c.recon_status = 'MISSING'
            then 'Bank has not processed this yet: chase it before the customer complains'
        when c.recon_status = 'DUPLICATE'
            then 'Bank paid twice: expect a reversal, do not spend the extra'
        when c.recon_status = 'PARTIAL'
            then 'Paid in parts: confirm the full amount has arrived'
        when c.recon_status = 'MULTIPLE_LINES'
            then 'Several lines that do not add up: investigate with the bank'
        when c.recon_status = 'AMOUNT_MISMATCH'
            then 'Wrong amount or fee: raise a dispute with the bank'
        when c.recon_status = 'LATE'
            then 'Paid late: no money lost, log it against the bank''s SLA'
        when c.recon_status = 'STATUS_MISMATCH'
            then 'Customer was charged for a FAILED payment: refund them or complete the order'
        when c.recon_status = 'UNKNOWN_RRN'
            then 'Bank line matches nothing we know: investigate'
    end                                                         as suggested_action

from classified c
left join calendar due_day  on due_day.calendar_date  = c.expected_settlement_date
left join calendar last_day on last_day.calendar_date = c.last_settlement_date
