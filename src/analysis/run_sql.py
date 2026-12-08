"""Step 3 - Run every SQL analysis in sql/ against DuckDB.

Each result is saved to results/sql/<file>.csv and a short preview is printed.
Key numbers are collected into results/sql_summary.json, which the dashboard and
the memo generator read (so every number in the write-up comes from a query).

Usage:
    python -m src.analysis.run_sql
"""
from __future__ import annotations

import pandas as pd

from src.common import RESULTS_DIR, SQL_DIR, SQL_RESULTS_DIR, connect, write_json


def run_all_sql(con) -> dict[str, pd.DataFrame]:
    out = {}
    files = sorted(SQL_DIR.glob("*.sql"))
    if not files:
        raise SystemExit(f"No .sql files found in {SQL_DIR}")
    SQL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    for path in files:
        sql = path.read_text(encoding="utf-8")
        question = next((l[2:].strip() for l in sql.splitlines() if l.startswith("-- Business question")), "")
        df = con.execute(sql).df()
        df.to_csv(SQL_RESULTS_DIR / f"{path.stem}.csv", index=False)
        out[path.stem] = df
        print(f"\n=== {path.name}  ({len(df):,} rows)")
        if question:
            print(f"    {question}")
        with pd.option_context("display.width", 140, "display.max_columns", 12):
            print(df.head(8).to_string(index=False))
    return out


def summarize(res: dict[str, pd.DataFrame], con) -> dict:
    s: dict = {}

    m = res["01_monthly_revenue"]
    s["revenue_total"] = float(m["revenue"].sum())
    s["orders_total"] = int(m["orders"].sum())
    s["aov"] = s["revenue_total"] / s["orders_total"] if s["orders_total"] else None
    s["first_month"] = str(m["purchase_month"].min())[:10]
    s["last_month"] = str(m["purchase_month"].max())[:10]
    best = m.loc[m["revenue"].idxmax()]
    s["best_month"] = {"month": str(best["purchase_month"])[:10], "revenue": float(best["revenue"])}

    rr = res["02_repeat_rate_by_state"]
    overall = rr[rr["state"] == "ALL"].iloc[0]
    s["customers_total"] = int(overall["customers"])
    s["repeat_rate_overall"] = float(overall["repeat_rate"])
    states = rr[(rr["state"] != "ALL") & (rr["customers"] >= 500)].sort_values("repeat_rate")
    if len(states) < 6:  # small datasets (e.g. --sample): relax the volume filter
        states = rr[(rr["state"] != "ALL") & (rr["customers"] >= 50)].sort_values("repeat_rate")
    s["repeat_rate_lowest_states"] = states.head(3)[["state", "customers", "repeat_rate"]].to_dict("records")
    s["repeat_rate_highest_states"] = states.tail(3)[["state", "customers", "repeat_rate"]].iloc[::-1].to_dict("records")

    late_overall = con.execute(
        "select avg(case when delivered_late then 1.0 else 0.0 end) from marts.fct_orders where delivered_late is not null"
    ).fetchone()[0]
    s["late_rate_overall"] = float(late_overall) if late_overall is not None else None
    s["late_rate_worst_states"] = res["05_late_rate_by_state"].head(5)[
        ["state", "delivered_orders", "late_rate"]].to_dict("records")
    s["late_rate_worst_sellers"] = res["06_late_rate_by_seller"].head(5)[
        ["seller_id", "delivered_orders", "late_rate", "avg_review_score"]].to_dict("records")

    sc = res["07_review_score_ontime_vs_late"].set_index("delivery")
    for k in ("late", "on_time"):
        if k in sc.index:
            s[f"avg_score_{k}"] = float(sc.loc[k, "avg_review_score"])
            s[f"share_1_2_stars_{k}"] = float(sc.loc[k, "share_1_2_stars"])
            s[f"reviewed_orders_{k}"] = int(sc.loc[k, "reviewed_orders"])

    neg = con.execute("select avg(case when is_negative then 1.0 else 0.0 end), count(*) from marts.fct_reviews").fetchone()
    s["negative_review_rate_overall"] = float(neg[0])
    s["reviews_total"] = int(neg[1])

    ff = res["08_fix_first_priority"]
    s["fix_first"] = {
        t: ff[(ff["entity_type"] == t) & (ff["excess_negative_reviews"] > 0)].head(5)[
            ["entity", "reviews", "negative_rate", "late_rate", "excess_negative_reviews"]].to_dict("records")
        for t in ("state", "seller", "category")
    }

    # Orders with no items (mostly 'unavailable' / 'canceled'): the customer paid but nothing shipped
    ni = con.execute("""
        select count(*), avg(case when is_negative then 1.0 else 0.0 end), avg(review_score)
        from marts.fct_reviews where main_category = 'no_items'
    """).fetchone()
    if ni and ni[0]:
        status = con.execute("""
            select order_status, count(*) n from marts.fct_orders
            where main_category = 'no_items' group by 1 order by n desc
        """).df()
        s["unfulfilled_orders"] = {
            "reviews": int(ni[0]),
            "negative_rate": float(ni[1]),
            "avg_score": float(ni[2]),
            "excess_negative_reviews": float(ni[0] * (ni[1] - s["negative_review_rate_overall"])),
            "by_status": status.to_dict("records"),
        }

    meta = con.execute("select is_sample from raw._load_meta").fetchone()
    s["is_sample_data"] = bool(meta[0]) if meta else False
    return s


def main() -> None:
    con = connect(read_only=True)
    res = run_all_sql(con)
    summary = summarize(res, con)
    con.close()
    print()
    write_json(RESULTS_DIR / "sql_summary.json", summary)


if __name__ == "__main__":
    main()
