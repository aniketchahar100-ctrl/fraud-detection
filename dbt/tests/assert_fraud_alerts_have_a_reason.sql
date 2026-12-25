-- Every alert must say which rule(s) it broke, and the count must agree with the flags.
-- An alert a reviewer can't explain is an alert they can't act on.

select txn_id, rules_hit, reasons
from {{ ref('fraud_alerts') }}
where rules_hit not between 1 and 4
   or reasons is null or reasons = ''
   or rules_hit <> length(reasons) - length(replace(reasons, ',', '')) + 1
