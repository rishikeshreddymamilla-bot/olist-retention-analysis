-- Business question: Who were the top 5 sellers by revenue each month?
-- Revenue is item price per seller (order_items level, so multi-seller orders are split correctly).
-- RANK() keeps ties; QUALIFY filters on the window result without a subquery.
with seller_month as (
    select
        cast(date_trunc('month', o.purchased_at) as date)   as purchase_month,
        i.seller_id,
        count(distinct i.order_id)                          as orders,
        sum(i.price)                                        as revenue
    from staging.stg_order_items i
    join marts.fct_orders o using (order_id)
    where o.is_valid_order
    group by 1, 2
)

select
    purchase_month,
    rank() over (partition by purchase_month order by revenue desc)   as seller_rank,
    seller_id,
    orders,
    round(revenue, 2)                                                   as revenue
from seller_month
qualify rank() over (partition by purchase_month order by revenue desc) <= 5
order by purchase_month, seller_rank;
