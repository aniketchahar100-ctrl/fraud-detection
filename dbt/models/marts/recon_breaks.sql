-- Only the problems: every row of recon_results that someone has to act on.
-- This is the ops team's daily work queue, biggest money first.

select *
from {{ ref('recon_results') }}
where is_break
order by break_value_paise desc
