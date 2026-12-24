-- A MATCHED row must really match: one bank line, the right money, on the right day.
-- (Catches a wrong order of the WHEN lines in recon_results.)

select recon_key, recon_status, bank_lines, difference_paise, expected_settlement_date, last_settlement_date
from {{ ref('recon_results') }}
where recon_status = 'MATCHED'
  and (bank_lines <> 1
       or abs(difference_paise) > {{ var('amount_tolerance_paise') }}
       or last_settlement_date <> expected_settlement_date)
