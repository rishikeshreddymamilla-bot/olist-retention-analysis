-- =====================================================================================
-- OPTIONAL - Cortex AI equivalents of the local AI step. The main project does NOT need this.
-- WARNING: Cortex AI functions are billed per token.
--   * Every query below is LIMITED TO 500 ROWS. Check the cost of the 500-row run first.
--   * Use the X-Small warehouse with auto-suspend from 01_setup_and_load.sql.
--   * Stay inside the free trial credits. Do not remove LIMIT 500 unless you have checked usage.
-- Function signatures are from the Snowflake docs (AI_SENTIMENT, AI_CLASSIFY, AI_TRANSLATE).
-- If a function is not found, it isn't enabled for your region/trial: stop there.
-- =====================================================================================
use warehouse olist_wh;
use schema olist.raw;

-- 1. Fixed 500-row sample so every query hits the same reviews (and you pay for 500, not 40k)
create or replace table review_sample_500 as
select * from reviews_clean
order by hash(order_id)
limit 500;

-- 2. Translate Portuguese -> English (handy for reading; not needed for the labels)
create or replace table cortex_translate_500 as
select
    order_id,
    comment_text,
    ai_translate(comment_text, 'pt', 'en') as comment_en
from review_sample_500;

-- 3. Sentiment + complaint type. AI_SENTIMENT returns an object whose "categories" array
--    holds the overall sentiment; AI_CLASSIFY returns an object with a "labels" array.
create or replace table cortex_review_ai as
select
    s.order_id,
    s.review_score,
    s.comment_text,
    ai_sentiment(s.comment_text)                                   as sentiment_raw,
    ai_sentiment(s.comment_text):categories[0]:sentiment::string   as sentiment_label,
    ai_classify(
        s.comment_text,
        ['late delivery', 'damaged or wrong item', 'missing item', 'seller communication', 'other', 'no complaint']
    )                                                              as classify_raw,
    ai_classify(
        s.comment_text,
        ['late delivery', 'damaged or wrong item', 'missing item', 'seller communication', 'other', 'no complaint']
    ):labels[0]::string                                            as complaint_type
from review_sample_500 s;
-- (Calling each function twice keeps the SQL readable; to halve cost, select only the *_raw
--  columns and extract the label in a second query from the stored table.)

-- 4. Same checks as the local validation step
select complaint_type, count(*) n from cortex_review_ai group by 1 order by n desc;

select
    review_score,
    count_if(sentiment_label = 'negative') as negative,
    count_if(sentiment_label = 'neutral')  as neutral,
    count_if(sentiment_label = 'positive') as positive,
    count_if(sentiment_label = 'mixed')    as mixed
from cortex_review_ai
group by 1 order by 1;

-- 5. When you're done: suspend the warehouse (it auto-suspends anyway after 60 s)
alter warehouse olist_wh suspend;
