-- One row per product, category translated to English (falls back to Portuguese, then 'unknown').
select
    p.product_id,
    p.category_pt,
    coalesce(t.category_en, p.category_pt, 'unknown')   as category,
    p.name_length,
    p.description_length,
    p.photos_qty,
    p.weight_g,
    p.length_cm,
    p.height_cm,
    p.width_cm
from {{ ref('stg_products') }} p
left join {{ ref('stg_category_translation') }} t using (category_pt)
