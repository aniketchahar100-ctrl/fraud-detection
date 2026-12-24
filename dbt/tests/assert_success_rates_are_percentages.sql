-- Every success rate must be between 0 and 100.

select payment_date, success_rate_pct, upi_success_rate_pct, card_success_rate_pct
from {{ ref('daily_kpis') }}
where success_rate_pct not between 0 and 100
   or upi_success_rate_pct not between 0 and 100
   or card_success_rate_pct not between 0 and 100
