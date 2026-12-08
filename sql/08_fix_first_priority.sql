-- Business question: Which states, sellers and categories should be fixed first?
-- Priority metric = "excess bad reviews": how many more 1-2 star reviews an entity
-- produced than it would have at the marketplace-wide rate:
--     excess = reviews * (entity_negative_rate - overall_negative_rate)
-- This rewards both a high bad-review rate AND volume, so a tiny seller with
-- 3 bad reviews does not outrank a big one with 300. Top 10 per entity type.
-- Orders with no items (never fulfilled) are excluded from the category ranking.
with r as (
    select
        customer_state,
        main_seller_id,
        main_category,
        case when is_negative then 1.0 else 0.0 end                     as neg,
        case when delivered_late then 1.0 when delivered_late = false then 0.0 end as late
    from marts.fct_reviews
),

overall as (
    select avg(neg) as overall_neg_rate from r
),

by_entity as (
    select 'state' as entity_type, customer_state as entity, count(*) as reviews,
           avg(neg) as neg_rate, avg(late) as late_rate
    from r group by 2
    union all
    select 'seller', main_seller_id, count(*), avg(neg), avg(late)
    from r where main_seller_id is not null group by 2
    union all
    select 'category', main_category, count(*), avg(neg), avg(late)
    from r where main_category <> 'no_items' group by 2   -- orders with no items are not a product category
)

select
    b.entity_type,
    rank() over (partition by b.entity_type order by b.reviews * (b.neg_rate - o.overall_neg_rate) desc) as priority_rank,
    b.entity,
    b.reviews,
    round(b.neg_rate, 4)                                    as negative_rate,
    round(o.overall_neg_rate, 4)                            as overall_negative_rate,
    round(b.late_rate, 4)                                   as late_rate,
    round(b.reviews * (b.neg_rate - o.overall_neg_rate), 1) as excess_negative_reviews
from by_entity b
cross join overall o
where b.reviews >= case b.entity_type when 'seller' then 30 else 100 end
qualify priority_rank <= 10
order by b.entity_type, priority_rank;
