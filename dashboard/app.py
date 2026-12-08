"""Streamlit dashboard - 3 pages, reads from DuckDB (read-only).

Run from the project root:
    streamlit run dashboard/app.py

Stop the dashboard (Ctrl+C) before re-running pipeline steps that WRITE to the
database (load, dbt, ai): DuckDB allows one writer at a time.
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.common import DB_PATH, RESULTS_DIR, read_json  # noqa: E402

st.set_page_config(page_title="Olist: complaints & retention", layout="wide")

NICE = {
    "late_delivery": "Late delivery", "damaged_wrong_item": "Damaged / wrong item", "missing_item": "Missing item",
    "seller_communication": "Seller communication", "other": "Other complaint", "no_complaint": "No complaint",
    "no_comment": "No comment", "no_review": "No review",
}


@st.cache_resource
def get_con():
    if not DB_PATH.exists():
        st.error(f"Database not found at {DB_PATH}. Run `python run_all.py` first.")
        st.stop()
    return duckdb.connect(str(DB_PATH), read_only=True)


@st.cache_data(ttl=300)
def q(sql: str) -> pd.DataFrame:
    return get_con().cursor().execute(sql).df()


@st.cache_data(ttl=300)
def has_table(schema: str, table: str) -> bool:
    return bool(q(f"select count(*) n from information_schema.tables "
                  f"where table_schema='{schema}' and table_name='{table}'")["n"][0])


def pct(x, d=1):
    return "n/a" if x is None or pd.isna(x) else f"{x * 100:.{d}f}%"


# ------------------------------------------------------------------ pages
def page_executive():
    st.title("Executive overview")
    k = q("""
        select
            sum(items_total) filter (where is_valid_order and n_items > 0)            as revenue,
            count(*) filter (where is_valid_order and n_items > 0)                    as orders,
            avg(case when delivered_late then 1.0 when delivered_late = false then 0.0 end) as late_rate
        from marts.fct_orders
    """).iloc[0]
    r = q("select avg(review_score) s, avg(case when is_negative then 1.0 else 0.0 end) neg from marts.fct_reviews").iloc[0]
    rep = q("select avg(case when n_valid_orders >= 2 then 1.0 else 0.0 end) r "
            "from marts.dim_customers where n_valid_orders >= 1").iloc[0]
    c = st.columns(6)
    c[0].metric("Revenue", f"R${k['revenue']:,.0f}")
    c[1].metric("Orders", f"{int(k['orders']):,}")
    c[2].metric("Avg order value", f"R${k['revenue'] / k['orders']:,.0f}")
    c[3].metric("Avg review", f"{r['s']:.2f} ★")
    c[4].metric("Late deliveries", pct(k["late_rate"]))
    c[5].metric("Repeat customers", pct(rep["r"], 2))

    m = q("""
        select purchase_month, sum(items_total) revenue, count(*) orders
        from marts.fct_orders where is_valid_order and n_items > 0
        group by 1 order by 1
    """)
    left, right = st.columns([2, 1])
    shown = m[m["orders"] >= 100]
    left.plotly_chart(px.line(shown, x="purchase_month", y="revenue", markers=True, title="Monthly revenue (R$)"),
                      width="stretch")
    if len(shown) < len(m):
        left.caption(f"{len(m) - len(shown)} partial months with fewer than 100 orders (the start and end of the "
                     "dataset) are hidden so they don't look like a collapse.")
    s = q("""
        select case when delivered_late then 'Late' else 'On time' end as delivery, review_score, count(*) n
        from marts.fct_reviews where delivered_late is not null group by 1, 2
    """)
    s["share"] = s["n"] / s.groupby("delivery")["n"].transform("sum")
    right.plotly_chart(px.bar(s, x="review_score", y="share", color="delivery", barmode="group",
                              title="Review stars: late vs on time"), width="stretch")

    stats = read_json(RESULTS_DIR / "stats.json")
    model = read_json(RESULTS_DIR / "metrics.json")
    st.subheader("Key findings")
    if stats and stats.get("late_vs_on_time"):
        lv = stats["late_vs_on_time"]
        st.markdown(
            f"- First-time customers with a **late** order come back within 180 days at **{pct(lv['late']['rate'], 2)}** "
            f"vs **{pct(lv['on_time']['rate'], 2)}** on time "
            f"(difference {lv['diff_late_minus_on_time'] * 100:+.2f} pp, 95% CI "
            f"{lv['ci_low'] * 100:+.2f} to {lv['ci_high'] * 100:+.2f} pp)."
        )
    if model:
        st.markdown(f"- 1-2★ review model: test AUC **{model['auc_test']:.2f}** on months after "
                    f"{model['train_until_month']} (lateness alone {model['auc_test_lateness_only']:.2f}).")
    if not stats:
        st.info("Run `python run_all.py --steps stats,model` to show statistical findings here.")
    st.caption("Associations from observational data, not causal effects.")


def page_complaints():
    st.title("Complaints")
    if not has_table("ai", "review_ai"):
        st.warning("AI results not found. Run `python -m src.ai.review_ai --limit 500` (or the full run).")
        return
    a = q("""
        select a.*, r.main_category, r.customer_state, r.delivered_late
        from ai.review_ai a join marts.fct_reviews r using (order_id)
    """)
    backend = a["ai_backend"].iloc[0] if len(a) else "?"
    st.caption(f"{len(a):,} reviews with comments scored by local AI (backend: {backend}).")

    unhappy = a[a["complaint_type"].notna() & (a["complaint_type"] != "no_complaint")]
    c1, c2 = st.columns(2)
    mix = unhappy["complaint_type"].map(NICE).value_counts().reset_index()
    mix.columns = ["complaint", "reviews"]
    c1.plotly_chart(px.bar(mix, x="reviews", y="complaint", orientation="h", title="Complaint-type mix (unhappy reviews)")
                    .update_layout(yaxis={"categoryorder": "total ascending"}), width="stretch")
    sent = a.groupby(["review_score", "sentiment_label"]).size().reset_index(name="n")
    c2.plotly_chart(px.bar(sent, x="review_score", y="n", color="sentiment_label",
                           title="AI sentiment by star rating",
                           color_discrete_map={"negative": "#d62728", "neutral": "#aaaaaa", "positive": "#2ca02c"}),
                    width="stretch")

    top_cats = unhappy["main_category"].value_counts().head(12).index
    by_cat = (unhappy[unhappy["main_category"].isin(top_cats)]
              .groupby(["main_category", "complaint_type"]).size().reset_index(name="n"))
    by_cat["complaint"] = by_cat["complaint_type"].map(NICE)
    st.plotly_chart(px.bar(by_cat, x="n", y="main_category", color="complaint", orientation="h",
                           title="Complaint mix in the 12 categories with most complaints")
                    .update_layout(yaxis={"categoryorder": "total ascending"}), width="stretch")

    themes = read_json(RESULTS_DIR / "ai_themes.json")
    st.subheader("AI themes per category (local LLM)")
    if themes and themes.get("themes"):
        st.caption(f"Summarized by {themes['model']} via Ollama from samples of 1-2★ reviews.")
        cols = st.columns(2)
        for i, (cat, txt) in enumerate(themes["themes"].items()):
            with cols[i % 2].expander(cat):
                st.markdown(txt)
    else:
        st.info("No theme summaries yet. Optional: install Ollama, `ollama pull llama3.2:3b`, "
                "then `python -m src.ai.summaries_ollama`.")

    st.subheader("Read the comments")
    choice = st.selectbox("Complaint type", [NICE[k] for k in NICE if k in set(unhappy["complaint_type"])])
    key = {v: k for k, v in NICE.items()}[choice]
    show = unhappy[unhappy["complaint_type"] == key][["review_score", "main_category", "customer_state", "text",
                                                      "zs_top_score"]]
    st.dataframe(show.head(200), width="stretch", hide_index=True)


def page_delivery():
    st.title("Delivery & retention")
    late = q("""
        select customer_state as state, count(*) delivered,
               avg(case when delivered_late then 1.0 else 0.0 end) late_rate
        from marts.fct_orders where delivered_late is not null
        group by 1 having count(*) >= 30 order by late_rate desc
    """)
    c1, c2 = st.columns(2)
    c1.plotly_chart(px.bar(late, x="state", y="late_rate", hover_data=["delivered"],
                           title="Late-delivery rate by customer state").update_yaxes(tickformat=".0%"),
                    width="stretch")
    bucket = q("""
        select
            case when days_late <= -10 then 'a) 10+ days early' when days_late <= -1 then 'b) 1-9 days early'
                 when days_late = 0 then 'c) on the day' when days_late <= 3 then 'd) 1-3 days late'
                 when days_late <= 10 then 'e) 4-10 days late' else 'f) 10+ days late' end as lateness,
            avg(review_score) avg_score, count(*) n
        from marts.fct_reviews where days_late is not null group by 1 order by 1
    """)
    c2.plotly_chart(px.bar(bucket, x="lateness", y="avg_score", hover_data=["n"], title="Average review by lateness")
                    .update_yaxes(range=[1, 5]), width="stretch")

    stats = read_json(RESULTS_DIR / "stats.json")
    st.subheader("180-day repurchase rate by complaint type (first orders)")
    if stats:
        g = pd.DataFrame(stats["by_complaint_group"])
        g["label"] = g["group"].map(NICE).fillna(g["group"])
        g["err_plus"] = g["ci_high"] - g["repurchase_rate"]
        g["err_minus"] = g["repurchase_rate"] - g["ci_low"]
        fig = px.bar(g.sort_values("repurchase_rate"), x="repurchase_rate", y="label", orientation="h",
                     error_x="err_plus", error_x_minus="err_minus", hover_data=["customers"],
                     title=f"Error bars = 95% CI. Labels from: {stats['complaint_label_source']}")
        fig.add_vline(x=stats["overall_repurchase_rate_180d"], line_dash="dash", annotation_text="overall")
        st.plotly_chart(fig.update_xaxes(tickformat=".1%"), width="stretch")
        chi = stats.get("chi_square_all_groups", {})
        if "p_value" in chi:
            st.caption(f"Chi-square (complaint types + no complaint): p = {chi['p_value']:.3g}, "
                       f"Cramér's V = {chi['cramers_v']:.3f}. Correlation, not causation.")
    else:
        st.info("Run `python run_all.py --steps stats` to see repurchase by complaint type.")

    st.subheader("Sellers to fix first")
    ff = RESULTS_DIR / "sql" / "08_fix_first_priority.csv"
    if ff.exists():
        df = pd.read_csv(ff)
        t = st.radio("Entity", ["seller", "state", "category"], horizontal=True)
        st.dataframe(df[df["entity_type"] == t].drop(columns=["entity_type"]), width="stretch", hide_index=True)
        st.caption("Ranked by excess 1-2★ reviews = reviews x (entity bad-review rate - marketplace rate).")
    else:
        st.info("Run `python run_all.py --steps sql` to compute the fix-first ranking.")


PAGES = {"Executive overview": page_executive, "Complaints": page_complaints, "Delivery & retention": page_delivery}


def main():
    st.sidebar.title("Olist retention")
    page = st.sidebar.radio("Page", list(PAGES))
    meta = q("select * from raw._load_meta") if has_table("raw", "_load_meta") else pd.DataFrame()
    if len(meta) and bool(meta["is_sample"][0]):
        st.sidebar.error("SYNTHETIC sample data - numbers are fake.")
    st.sidebar.caption(f"DB: {DB_PATH.name}")
    PAGES[page]()


main()
