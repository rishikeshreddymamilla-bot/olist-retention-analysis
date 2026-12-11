"""Export a Power BI-ready star schema from DuckDB to CSV files in data/powerbi/.

Power BI Desktop can't read a DuckDB file directly, so this writes one fact table and
four dimension tables as UTF-8 CSVs that Power BI loads with Get Data -> Text/CSV.

    fact_orders.csv    one row per order: money, delivery, review, AI complaint + sentiment, repurchase
    dim_date.csv       one row per calendar day (for time intelligence: MoM, YoY)
    dim_customer.csv   one row per person (customer_unique_id)
    dim_seller.csv     one row per seller
    dim_category.csv   one row per product category

Flags are exported as 1/0 so DAX can average them directly (AVERAGE ignores blanks):
is_late is blank when the order was never delivered; repurchase_180d is blank when the order
has no full 180-day follow-up window.

    python tools/export_powerbi.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.common import DATA_DIR, connect, table_exists  # noqa: E402

OUT = DATA_DIR / "powerbi"


def main() -> None:
    con = connect(read_only=True)
    if not table_exists(con, "marts", "fct_orders"):
        raise SystemExit("marts.fct_orders not found. Run: python run_all.py --steps load,dbt")
    has_ai = table_exists(con, "ai", "review_ai")
    ai_cols = ("a.complaint_type, a.sentiment_label," if has_ai else
               "cast(null as varchar) as complaint_type, cast(null as varchar) as sentiment_label,")
    ai_join = "left join ai.review_ai a on a.order_id = o.order_id" if has_ai else ""
    OUT.mkdir(parents=True, exist_ok=True)

    queries = {
        "fact_orders": f"""
            select
                o.order_id,
                cast(o.purchased_at as date)                                    as purchase_date,
                o.customer_unique_id,
                o.main_seller_id                                                as seller_id,
                o.main_category                                                 as category,
                o.customer_state,
                o.order_status,
                case when o.is_valid_order then 1 else 0 end                    as is_valid_order,
                o.n_items,
                round(o.items_price, 2)                                         as items_price,
                round(o.items_freight, 2)                                       as freight,
                round(o.items_total, 2)                                         as order_total,
                round(o.customer_seller_km, 1)                                  as customer_seller_km,
                o.delivery_days,
                o.days_late,
                case when o.delivered_late then 1 when o.delivered_late = false then 0 end as is_late,
                case
                    when o.days_late is null then null
                    when o.days_late <= -10 then '1. 10+ days early'
                    when o.days_late <= -1  then '2. 1-9 days early'
                    when o.days_late = 0    then '3. On the day'
                    when o.days_late <= 3   then '4. 1-3 days late'
                    when o.days_late <= 10  then '5. 4-10 days late'
                    else '6. 10+ days late'
                end                                                             as lateness_bucket,
                r.review_score,
                case when r.review_score <= 2 then 1 when r.review_score is not null then 0 end as is_bad_review,
                case when r.has_comment then 1 when r.review_score is not null then 0 end      as has_comment,
                {ai_cols}
                case
                    when r.review_score is null then 'No review'
                    when not r.has_comment then 'No comment'
                    else coalesce(a.complaint_type, 'Not scored')
                end                                                             as complaint_group,
                o.customer_order_seq,
                case when o.customer_order_seq = 1 then 1 else 0 end            as is_first_order,
                case when o.repurchase_180d then 1 when o.repurchase_180d = false then 0 end as repurchase_180d
            from marts.fct_orders o
            left join marts.fct_reviews r on r.order_id = o.order_id
            {ai_join}
        """,
        "dim_date": """
            with bounds as (
                select cast(date_trunc('year', min(purchased_at)) as date) as d0,
                       cast(max(purchased_at) as date) as d1
                from marts.fct_orders
            )
            select
                cast(d as date)                         as date,
                year(d)                                 as year,
                quarter(d)                              as quarter,
                month(d)                                as month_number,
                strftime(d, '%b')                       as month_name,
                strftime(d, '%Y-%m')                    as year_month,
                cast(date_trunc('month', d) as date)    as month_start,
                isodow(d)                               as weekday_number,
                strftime(d, '%a')                       as weekday_name
            from bounds, range(bounds.d0, bounds.d1 + interval 1 day, interval 1 day) t(d)
        """,
        "dim_customer": """
            select customer_unique_id, customer_state, customer_city,
                   cast(first_order_at as date) as first_order_date,
                   n_valid_orders, case when is_repeat_customer then 1 else 0 end as is_repeat_customer,
                   round(lifetime_value, 2) as lifetime_value
            from marts.dim_customers
        """,
        "dim_seller": """
            select seller_id, seller_state, seller_city, n_orders, round(revenue, 2) as revenue
            from marts.dim_sellers
        """,
        "dim_category": """
            select distinct main_category as category,
                   case when main_category in ('no_items', 'uncategorized') then 0 else 1 end as is_real_category
            from marts.fct_orders
        """,
    }
    for name, sql in queries.items():
        path = OUT / f"{name}.csv"
        con.execute(f"copy ({sql}) to '{path.as_posix()}' (header, delimiter ',')")
        n = con.execute(f"select count(*) from read_csv_auto('{path.as_posix()}')").fetchone()[0]
        print(f"  {path.relative_to(ROOT)}  {n:,} rows")
    con.close()
    if not has_ai:
        print("NOTE: ai.review_ai not found, so complaint_type and sentiment_label are empty.")
    print(f"\nDone. In Power BI Desktop: Get Data -> Text/CSV -> pick each file in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
