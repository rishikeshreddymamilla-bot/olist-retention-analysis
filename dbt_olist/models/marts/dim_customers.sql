-- One row per real person (customer_unique_id).
select
    customer_unique_id,
    arg_min(customer_state, purchased_at)                       as customer_state,
    arg_min(customer_city, purchased_at)                        as customer_city,
    arg_min(customer_zip_prefix, purchased_at)                  as customer_zip_prefix,
    min(purchased_at)                                           as first_order_at,
    max(purchased_at)                                           as last_order_at,
    count(*)                                                    as n_orders,
    count(*) filter (where is_valid_order)                      as n_valid_orders,
    count(*) filter (where is_valid_order) >= 2                 as is_repeat_customer,
    coalesce(sum(items_total) filter (where is_valid_order), 0) as lifetime_value
from {{ ref('fct_orders') }}
where customer_unique_id is not null
group by 1
