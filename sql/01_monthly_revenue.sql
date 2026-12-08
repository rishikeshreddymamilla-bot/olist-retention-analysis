-- Business question: How are revenue, order volume and average order value (AOV) trending month by month?
-- Revenue = item price + freight of valid (not canceled / unavailable) orders that have items.
-- AOV = revenue / orders.
select
    purchase_month,
    count(*)                                    as orders,
    round(sum(items_total), 2)                  as revenue,
    round(sum(items_total) / count(*), 2)       as aov
from marts.fct_orders
where is_valid_order
  and n_items > 0
group by purchase_month
order by purchase_month;
