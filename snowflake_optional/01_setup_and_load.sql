-- =====================================================================================
-- OPTIONAL - Snowflake free trial setup and load. The main project does NOT need this.
-- WARNING: use an X-SMALL warehouse with AUTO_SUSPEND, stay inside the free trial credits,
--          and test the Cortex queries in 02_cortex_ai.sql on 500 rows first.
-- =====================================================================================

-- 1. Warehouse: X-Small, suspends after 60 s idle, resumes automatically
create warehouse if not exists olist_wh
    warehouse_size = 'XSMALL'
    auto_suspend = 60
    auto_resume = true
    initially_suspended = true;

-- 2. Safety net: suspend the warehouse after 5 credits (needs ACCOUNTADMIN)
create or replace resource monitor olist_monitor
    with credit_quota = 5
    triggers on 80 percent do notify
             on 100 percent do suspend;
alter warehouse olist_wh set resource_monitor = olist_monitor;

use warehouse olist_wh;
create database if not exists olist;
create schema if not exists olist.raw;
use schema olist.raw;

-- 3. File format + internal stage for the CSVs
create or replace file format olist_csv
    type = csv
    field_optionally_enclosed_by = '"'
    skip_header = 1
    null_if = ('')
    empty_field_as_null = true
    encoding = 'UTF8';

create or replace stage olist_stage file_format = olist_csv;
-- Upload the 9 files to @olist_stage now (Snowsight UI or SnowSQL PUT), then:
list @olist_stage;

-- 4. Raw tables (all text, like the local DuckDB raw schema)
create or replace table orders (order_id string, customer_id string, order_status string,
    order_purchase_timestamp string, order_approved_at string, order_delivered_carrier_date string,
    order_delivered_customer_date string, order_estimated_delivery_date string);
create or replace table order_items (order_id string, order_item_id string, product_id string,
    seller_id string, shipping_limit_date string, price string, freight_value string);
create or replace table order_payments (order_id string, payment_sequential string, payment_type string,
    payment_installments string, payment_value string);
create or replace table order_reviews (review_id string, order_id string, review_score string,
    review_comment_title string, review_comment_message string, review_creation_date string,
    review_answer_timestamp string);
create or replace table customers (customer_id string, customer_unique_id string,
    customer_zip_code_prefix string, customer_city string, customer_state string);
create or replace table sellers (seller_id string, seller_zip_code_prefix string, seller_city string,
    seller_state string);
create or replace table products (product_id string, product_category_name string,
    product_name_lenght string, product_description_lenght string, product_photos_qty string,
    product_weight_g string, product_length_cm string, product_height_cm string, product_width_cm string);
create or replace table geolocation (geolocation_zip_code_prefix string, geolocation_lat string,
    geolocation_lng string, geolocation_city string, geolocation_state string);
create or replace table product_category_name_translation (product_category_name string,
    product_category_name_english string);

-- 5. Load (pattern matches the compressed files PUT creates as well)
copy into orders         from @olist_stage pattern = '.*olist_orders_dataset.csv.*';
copy into order_items    from @olist_stage pattern = '.*olist_order_items_dataset.csv.*';
copy into order_payments from @olist_stage pattern = '.*olist_order_payments_dataset.csv.*';
copy into order_reviews  from @olist_stage pattern = '.*olist_order_reviews_dataset.csv.*';
copy into customers      from @olist_stage pattern = '.*olist_customers_dataset.csv.*';
copy into sellers        from @olist_stage pattern = '.*olist_sellers_dataset.csv.*';
copy into products       from @olist_stage pattern = '.*olist_products_dataset.csv.*';
copy into geolocation    from @olist_stage pattern = '.*olist_geolocation_dataset.csv.*';
copy into product_category_name_translation from @olist_stage pattern = '.*product_category_name_translation.csv.*';

-- 6. Quick check
select 'orders' t, count(*) n from orders union all
select 'order_reviews', count(*) from order_reviews union all
select 'order_items', count(*) from order_items;

-- 7. A typed review view for the AI queries (same idea as dbt fct_reviews)
create or replace view olist.raw.reviews_clean as
select
    order_id,
    review_id,
    try_to_number(review_score) as review_score,
    trim(concat_ws('. ', coalesce(review_comment_title, ''), coalesce(review_comment_message, ''))) as comment_text
from order_reviews
where coalesce(review_comment_message, review_comment_title) is not null
qualify row_number() over (partition by order_id order by review_answer_timestamp desc) = 1;
