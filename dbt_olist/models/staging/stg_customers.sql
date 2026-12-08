-- customer_id is per order; customer_unique_id identifies the real person across orders.
select
    customer_id,
    customer_unique_id,
    lpad(trim(customer_zip_code_prefix), 5, '0')    as customer_zip_prefix,
    lower(trim(customer_city))                      as customer_city,
    upper(trim(customer_state))                     as customer_state
from {{ source('raw', 'customers') }}
