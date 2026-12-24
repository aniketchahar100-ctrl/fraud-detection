-- Every payment must be for more than ₹0.

select txn_id, amount_paise
from {{ ref('stg_payments') }}
where amount_paise <= 0
