-- One row per seller with location and volume.
with item_stats as (
    select
        seller_id,
        count(distinct order_id)    as n_orders,
        count(*)                    as n_items,
        sum(price)                  as revenue
    from {{ ref('stg_order_items') }}
    group by 1
)

select
    s.seller_id,
    s.seller_state,
    s.seller_city,
    s.seller_zip_prefix,
    g.lat                               as seller_lat,
    g.lng                               as seller_lng,
    coalesce(i.n_orders, 0)             as n_orders,
    coalesce(i.n_items, 0)              as n_items,
    coalesce(i.revenue, 0)              as revenue
from {{ ref('stg_sellers') }} s
left join {{ ref('stg_geolocation') }} g on s.seller_zip_prefix = g.zip_prefix
left join item_stats i on s.seller_id = i.seller_id
