-- One row per order: money, delivery performance, distance and retention outcome.
--
-- Key definitions
--   delivered_late   : delivered (customer date) after the estimated delivery date (compared as dates)
--   days_late        : delivered date - estimated date in days (negative = early)
--   valid order      : order_status not in ('canceled', 'unavailable')
--   repurchase_180d  : the same person (customer_unique_id) placed another valid order
--                      more than 1 day and at most followup_days after this purchase.
--                      Only defined when the order has a full follow-up window
--                      (has_followup); otherwise NULL, so recent orders are not
--                      wrongly counted as "did not come back".

with orders as (
    select * from {{ ref('stg_orders') }}
),

customers as (
    select * from {{ ref('stg_customers') }}
),

items as (
    select
        order_id,
        count(*)                    as n_items,
        count(distinct seller_id)   as n_sellers,
        sum(price)                  as items_price,
        sum(freight_value)          as items_freight
    from {{ ref('stg_order_items') }}
    group by 1
),

-- the most expensive item defines the order's "main" seller and category
main_item as (
    select order_id, seller_id as main_seller_id, product_id as main_product_id
    from {{ ref('stg_order_items') }}
    qualify row_number() over (partition by order_id order by price desc, order_item_id) = 1
),

products as (
    select
        p.product_id,
        coalesce(t.category_en, p.category_pt) as category
    from {{ ref('stg_products') }} p
    left join {{ ref('stg_category_translation') }} t using (category_pt)
),

payments as (
    select
        order_id,
        sum(payment_value)                       as payment_total,
        max(payment_installments)                as max_installments,
        arg_max(payment_type, payment_value)     as main_payment_type
    from {{ ref('stg_order_payments') }}
    group by 1
),

geo as (
    select * from {{ ref('stg_geolocation') }}
),

sellers as (
    select * from {{ ref('stg_sellers') }}
),

base as (
    select
        o.order_id,
        o.customer_id,
        c.customer_unique_id,
        c.customer_state,
        c.customer_city,
        c.customer_zip_prefix,
        o.order_status,
        o.order_status not in ('canceled', 'unavailable')               as is_valid_order,
        o.purchased_at,
        cast(date_trunc('month', o.purchased_at) as date)               as purchase_month,
        o.approved_at,
        o.delivered_at,
        o.estimated_delivery_at,
        coalesce(i.n_items, 0)                                          as n_items,
        coalesce(i.n_sellers, 0)                                        as n_sellers,
        coalesce(i.items_price, 0)                                      as items_price,
        coalesce(i.items_freight, 0)                                    as items_freight,
        coalesce(i.items_price, 0) + coalesce(i.items_freight, 0)       as items_total,
        pay.payment_total,
        pay.payment_total - (coalesce(i.items_price, 0) + coalesce(i.items_freight, 0)) as payment_gap,
        pay.max_installments,
        pay.main_payment_type,
        mi.main_seller_id,
        mi.main_product_id,
        -- 'no_items' = order with no items (mostly canceled / unavailable, never fulfilled);
        -- 'uncategorized' = product without a category in Olist's catalogue
        case
            when coalesce(i.n_items, 0) = 0 then 'no_items'
            when pr.category is null or pr.category = 'unknown' then 'uncategorized'
            else pr.category
        end                                                             as main_category,
        s.seller_state                                                  as main_seller_state,
        case
            when o.delivered_at is not null and o.estimated_delivery_at is not null
            then cast(o.delivered_at as date) > cast(o.estimated_delivery_at as date)
        end                                                             as delivered_late,
        case
            when o.delivered_at is not null and o.estimated_delivery_at is not null
            then date_diff('day', cast(o.estimated_delivery_at as date), cast(o.delivered_at as date))
        end                                                             as days_late,
        date_diff('day', o.purchased_at, o.delivered_at)                as delivery_days,
        {{ haversine_km('gc.lat', 'gc.lng', 'gs.lat', 'gs.lng') }}      as customer_seller_km
    from orders o
    left join customers c on o.customer_id = c.customer_id
    left join items i on o.order_id = i.order_id
    left join main_item mi on o.order_id = mi.order_id
    left join products pr on mi.main_product_id = pr.product_id
    left join payments pay on o.order_id = pay.order_id
    left join sellers s on mi.main_seller_id = s.seller_id
    left join geo gc on c.customer_zip_prefix = gc.zip_prefix
    left join geo gs on s.seller_zip_prefix = gs.zip_prefix
),

valid as (
    select
        order_id,
        customer_unique_id,
        purchased_at,
        row_number() over (partition by customer_unique_id order by purchased_at, order_id) as customer_order_seq
    from base
    where is_valid_order
),

-- next valid order by the same person that is at least 1 day later
-- (same-day orders are usually one basket split into several orders)
next_order as (
    select
        a.order_id,
        min(b.purchased_at) as next_order_at
    from valid a
    join valid b
      on a.customer_unique_id = b.customer_unique_id
     and b.purchased_at > a.purchased_at + interval 1 day
    group by 1
),

bounds as (
    select max(purchased_at) as max_purchased_at from orders
)

select
    base.*,
    v.customer_order_seq,
    n.next_order_at,
    date_diff('day', base.purchased_at, n.next_order_at)                       as days_to_next_order,
    base.purchased_at <= bounds.max_purchased_at - to_days({{ var('followup_days') }}) as has_followup,
    case
        when base.is_valid_order
         and base.purchased_at <= bounds.max_purchased_at - to_days({{ var('followup_days') }})
        then coalesce(date_diff('day', base.purchased_at, n.next_order_at) <= {{ var('followup_days') }}, false)
    end                                                                         as repurchase_180d
from base
left join valid v on base.order_id = v.order_id
left join next_order n on base.order_id = n.order_id
cross join bounds
