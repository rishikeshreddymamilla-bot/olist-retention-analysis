-- Reviews. The raw file has a few orders with more than one review; we keep the
-- most recently answered review per order so the grain is one row per order_id.
with src as (
    select
        review_id,
        order_id,
        try_cast(review_score as integer)                       as review_score,
        nullif(trim(review_comment_title), '')                  as comment_title,
        nullif(trim(review_comment_message), '')                as comment_message,
        try_cast(review_creation_date as timestamp)             as review_created_at,
        try_cast(review_answer_timestamp as timestamp)          as review_answered_at
    from {{ source('raw', 'order_reviews') }}
)

select *
from src
qualify row_number() over (
    partition by order_id
    order by review_answered_at desc nulls last, review_id
) = 1
