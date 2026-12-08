-- Business question: How much lower are review scores when an order arrives late?
-- Compares delivered orders that arrived on time / early vs late, plus the share of 1-2 star reviews.
select
    case when delivered_late then 'late' else 'on_time' end             as delivery,
    count(*)                                                            as reviewed_orders,
    round(avg(review_score), 3)                                         as avg_review_score,
    round(avg(case when review_score <= 2 then 1.0 else 0.0 end), 4)    as share_1_2_stars,
    round(avg(case when review_score = 5 then 1.0 else 0.0 end), 4)     as share_5_stars
from marts.fct_reviews
where delivered_late is not null
group by 1
order by 1;
