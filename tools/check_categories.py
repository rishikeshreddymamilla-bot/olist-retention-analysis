"""Quick check: how do orders with no items (never fulfilled) and uncategorized products compare?

    python tools/check_categories.py
"""
from pathlib import Path

import duckdb

db = Path(__file__).resolve().parents[1] / "data" / "olist.duckdb"
con = duckdb.connect(str(db), read_only=True)
print(con.sql("""
    select
        case when main_category in ('no_items', 'uncategorized') then main_category
             else 'all real categories' end                                as grp,
        count(*)                                                           as reviews,
        round(avg(case when review_score <= 2 then 1.0 else 0.0 end), 3)   as bad_review_rate,
        round(avg(review_score), 2)                                        as avg_stars
    from marts.fct_reviews
    group by 1
    order by bad_review_rate desc
"""))
print(con.sql("""
    select order_status, count(*) as orders_without_items
    from marts.fct_orders
    where main_category = 'no_items'
    group by 1
    order by 2 desc
"""))
