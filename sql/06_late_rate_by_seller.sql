-- Business question: Which sellers deliver late most often (among sellers with real volume)?
-- Seller = seller of the order's most expensive item. Minimum 30 delivered orders.
select
    o.main_seller_id                                                    as seller_id,
    s.seller_state,
    count(*)                                                            as delivered_orders,
    sum(case when o.delivered_late then 1 else 0 end)                   as late_orders,
    round(avg(case when o.delivered_late then 1.0 else 0.0 end), 4)     as late_rate,
    round(avg(r.review_score), 2)                                       as avg_review_score
from marts.fct_orders o
left join marts.dim_sellers s on o.main_seller_id = s.seller_id
left join marts.fct_reviews r on o.order_id = r.order_id
where o.delivered_late is not null
group by 1, 2
having count(*) >= 30
order by late_rate desc, delivered_orders desc;
