-- A merchant can't give back more than the customer paid, and only a payment
-- that SUCCEEDED can be refunded or disputed (no money moved on a failed one).

select txn_id, status, amount_paise, refunded_paise, has_chargeback, kept_paise
from {{ ref('fct_transactions') }}
where refunded_paise > amount_paise
   or (not is_success and (is_refunded or has_chargeback))
   or kept_paise < 0
