-- One row per reviewed order, with the order context needed for complaint analysis.
-- comment_text = title + message (either can be empty); the AI step reads this column.
select
    r.review_id,
    r.order_id,
    r.review_score,
    r.comment_title,
    r.comment_message,
    trim(concat_ws('. ', r.comment_title, r.comment_message))       as comment_text,
    (r.comment_title is not null or r.comment_message is not null)  as has_comment,
    r.review_score <= 2                                             as is_negative,
    r.review_created_at,
    r.review_answered_at,
    o.customer_unique_id,
    o.customer_state,
    o.main_seller_id,
    o.main_category,
    o.purchase_month,
    o.order_status,
    o.delivered_late,
    o.days_late,
    o.customer_order_seq,
    o.has_followup,
    o.repurchase_180d
from {{ ref('stg_order_reviews') }} r
join {{ ref('fct_orders') }} o using (order_id)
