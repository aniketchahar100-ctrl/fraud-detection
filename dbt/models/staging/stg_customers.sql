-- One clean row per customer.

select
    customer_id,
    trim(customer_name)     as customer_name,
    home_city,
    bank,
    device_id               as usual_device_id,
    payment_method          as usual_payment_method
from {{ source('raw', 'raw_customers') }}
