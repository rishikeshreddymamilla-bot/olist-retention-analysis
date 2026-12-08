-- Business question: What share of customers buy more than once, overall and in each state?
-- A customer is a real person (customer_unique_id), not customer_id (which changes every order).
-- repeat_rate = customers with 2+ valid orders / customers with 1+ valid order.
-- GROUPING SETS gives the per-state rows plus one overall row (state = 'ALL') in one query.
select
    coalesce(customer_state, 'ALL')                                         as state,
    count(*)                                                                as customers,
    sum(case when n_valid_orders >= 2 then 1 else 0 end)                    as repeat_customers,
    round(avg(case when n_valid_orders >= 2 then 1.0 else 0.0 end), 4)      as repeat_rate
from marts.dim_customers
where n_valid_orders >= 1
group by grouping sets ((customer_state), ())
order by customers desc;
