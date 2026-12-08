-- Business question: In which months did each category sell above or below its own normal level?
-- We compare each category's monthly revenue to that category's average month,
-- computed with a window function: AVG() OVER (PARTITION BY category).
with monthly as (
    select
        main_category       as category,
        purchase_month,
        count(*)            as orders,
        sum(items_total)    as revenue
    from marts.fct_orders
    where is_valid_order
      and n_items > 0
    group by 1, 2
)

select
    category,
    purchase_month,
    orders,
    round(revenue, 2)                                                       as revenue,
    round(avg(revenue) over (partition by category), 2)                     as category_avg_monthly_revenue,
    round(revenue - avg(revenue) over (partition by category), 2)           as diff_vs_category_avg,
    round(revenue / nullif(avg(revenue) over (partition by category), 0) - 1, 4) as pct_vs_category_avg
from monthly
order by category, purchase_month;
