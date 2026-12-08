"""Step 9 - Write reports/memo.md, reports/slides_outline.md and the README findings block.

Every number comes from results/*.json (written by the SQL, AI-validation, stats and
model steps). Nothing is typed by hand, so re-running the pipeline updates the write-up.
If a results file is missing, the text says which step to run instead of guessing.

Usage:
    python -m src.report.build_report
"""
from __future__ import annotations

import re
from datetime import date

from src.common import REPORTS_DIR, RESULTS_DIR, ROOT, read_json

MISSING = "_(not computed yet - run step `{step}`)_"
NICE = {
    "late_delivery": "late delivery", "damaged_wrong_item": "damaged/wrong item", "missing_item": "missing item",
    "seller_communication": "seller communication", "other": "other complaint", "no_complaint": "no complaint",
    "no_comment": "review without comment", "no_review": "no review",
}


def pct(x, d=1):
    return "n/a" if x is None else f"{x * 100:.{d}f}%"


def pp(x, d=1):
    return "n/a" if x is None else f"{x * 100:+.{d}f} pp"


def money(x):
    return "n/a" if x is None else f"R${x:,.0f}"


def load():
    return {
        "sql": read_json(RESULTS_DIR / "sql_summary.json"),
        "stats": read_json(RESULTS_DIR / "stats.json"),
        "model": read_json(RESULTS_DIR / "metrics.json"),
        "val": read_json(RESULTS_DIR / "ai_validation.json"),
        "themes": read_json(RESULTS_DIR / "ai_themes.json"),
    }


def complaint_lines(stats: dict, k: int = 5) -> list[str]:
    """Complaint types ranked by how much lower their repeat rate is vs no-complaint customers."""
    groups = [g for g in stats["by_complaint_group"]
              if g["group"] in ("late_delivery", "damaged_wrong_item", "missing_item", "seller_communication", "other")
              and g.get("diff_vs_no_complaint") is not None]
    groups.sort(key=lambda g: g["diff_vs_no_complaint"])
    out = []
    for g in groups[:k]:
        sig = "CI excludes 0" if g["diff_ci_high"] < 0 or g["diff_ci_low"] > 0 else "CI includes 0, not conclusive"
        out.append(
            f"{NICE[g['group']]}: {pct(g['repurchase_rate'], 2)} come back "
            f"({pp(g['diff_vs_no_complaint'], 2)} vs no-complaint, 95% CI {pp(g['diff_ci_low'], 2)} "
            f"to {pp(g['diff_ci_high'], 2)}; n={g['customers']:,}; {sig})"
        )
    return out


def biggest_complaint(stats: dict) -> tuple[str, int] | None:
    groups = [g for g in stats["by_complaint_group"]
              if g["group"] in ("late_delivery", "damaged_wrong_item", "missing_item", "seller_communication")]
    if not groups:
        return None
    g = max(groups, key=lambda g: g["customers"])
    return NICE[g["group"]], g["customers"]


def fix_first_lines(sql: dict) -> dict[str, str]:
    out = {}
    for t in ("state", "category", "seller"):
        items = sql["fix_first"].get(t, [])[:3]
        if not items:
            out[t] = "none above the marketplace average with enough volume"
            continue
        parts = []
        for it in items:
            name = it["entity"] if t != "seller" else f"seller {str(it['entity'])[:8]}…"
            parts.append(f"{name} ({pct(it['negative_rate'])} bad reviews, late {pct(it['late_rate'])}, "
                         f"+{it['excess_negative_reviews']:.0f} excess)")
        out[t] = "; ".join(parts)
    return out


def memo(d: dict) -> str:
    sql, st, mo, val = d["sql"], d["stats"], d["model"], d["val"]
    L = ["# Memo: Why unhappy Olist customers don't come back - and what to fix first",
         f"_Generated {date.today().isoformat()} from results/*.json by src/report/build_report.py_", ""]
    if sql and sql.get("is_sample_data"):
        L += ["> **WARNING: built from SYNTHETIC sample data. These numbers are fake. "
              "Load the real Kaggle data and re-run before sharing.**", ""]

    L += ["## Question",
          "What do unhappy customers complain about, how much does each complaint type lower the chance "
          "they buy again, and which states, sellers and categories should be fixed first?", ""]

    L.append("## Answer in brief")
    if sql and st and st.get("late_vs_on_time"):
        lv = st["late_vs_on_time"]
        hurts_ratings = sql.get("avg_score_late", 5) < sql.get("avg_score_on_time", 0)
        sig = lv["ci_high"] < 0
        tiny = abs(lv["cohens_h"]) < 0.2
        if hurts_ratings and sig and tiny:
            lead = ("**Late delivery mainly hurts ratings; its link to repurchase is real but very small "
                    f"(Cohen's h {lv['cohens_h']:.2f}, {lv['effect_size_label']}).**")
        elif hurts_ratings and sig:
            lead = "**Late delivery is the clearest lever: it hurts both ratings and repurchase.**"
        elif hurts_ratings:
            lead = "**Late delivery hurts ratings; its link to repurchase is not conclusive here.**"
        else:
            lead = "**Late delivery: no clear link to ratings or repurchase here.**"
        L.append(f"- {lead} {pct(sql['late_rate_overall'])} of delivered orders arrive late. "
                 f"Late orders average {sql.get('avg_score_late', float('nan')):.2f}★ vs "
                 f"{sql.get('avg_score_on_time', float('nan')):.2f}★ on time, and late first-time customers come back "
                 f"within 180 days at {pct(lv['late']['rate'], 2)} vs {pct(lv['on_time']['rate'], 2)} "
                 f"({pp(lv['diff_late_minus_on_time'], 2)}, 95% CI {pp(lv['ci_low'], 2)} to {pp(lv['ci_high'], 2)}).")
    else:
        L.append("- Delivery vs retention: " + MISSING.format(step="sql, stats"))
    if st:
        bc = biggest_complaint(st)
        if bc:
            L.append(f"- **Most common complaint among first-time customers:** {bc[0]} ({bc[1]:,} customers).")
        chi = st.get("chi_square_all_groups", {})
        if "p_value" in chi:
            size = "very small" if chi["cramers_v"] < 0.1 else "small" if chi["cramers_v"] < 0.3 else "large"
            verdict = "differs" if chi["p_value"] < 0.05 else "does not clearly differ"
            L.append(f"- Repurchase {verdict} between complaint groups and happy customers (chi-square "
                     f"p={chi['p_value']:.3g}, Cramér's V={chi['cramers_v']:.3f}, a {size} effect). The base "
                     f"180-day repurchase rate is only {pct(st['overall_repurchase_rate_180d'], 2)}, so retention "
                     f"is low for everyone, complaint or not.")
            ct = st.get("chi_square_complaint_types_only", {})
            if "p_value" in ct:
                same = ct["p_value"] >= 0.05
                L.append(f"- Complaint types {'do not differ from each other' if same else 'differ from each other'} "
                         f"in repurchase (p={ct['p_value']:.3g}), so "
                         f"{'which complaint matters less than whether there was one' if same else 'some complaints lose more customers than others'}.")
    else:
        L.append("- Complaint impact: " + MISSING.format(step="stats"))
    uf = sql.get("unfulfilled_orders") if sql else None
    if uf:
        L.append(f"- **Orders that were never fulfilled are the worst experience:** {pct(uf['negative_rate'])} of "
                 f"them get 1-2★ (avg {uf['avg_score']:.2f}★) vs {pct(sql['negative_review_rate_overall'])} overall, "
                 f"about {uf['excess_negative_reviews']:,.0f} excess bad reviews from {uf['reviews']:,} reviewed orders.")
    L.append("")

    L.append("## Evidence")
    if sql:
        L.append(f"- Scope: {sql['orders_total']:,} valid orders, {money(sql['revenue_total'])} revenue, "
                 f"AOV {money(sql['aov'])}, {sql['first_month'][:7]} to {sql['last_month'][:7]}; "
                 f"{sql['customers_total']:,} customers, repeat rate {pct(sql['repeat_rate_overall'], 2)}.")
        L.append(f"- 1-2★ reviews: {pct(sql.get('share_1_2_stars_late'))} of late orders vs "
                 f"{pct(sql.get('share_1_2_stars_on_time'))} of on-time orders.")
    if st:
        L.append("- Repeat rate by complaint type (first orders, 180 days):")
        L += [f"  - {line}" for line in complaint_lines(st)]
    if mo:
        share = ("so delivery lateness carries most of the signal"
                 if mo["auc_test_lateness_only"] >= mo["auc_test"] - 0.03
                 else "so price, freight, distance and category add real signal beyond lateness")
        L.append(f"- A logistic regression predicts 1-2★ reviews on later, unseen months with AUC "
                 f"{mo['auc_test']:.2f} (lateness alone: {mo['auc_test_lateness_only']:.2f}), {share}.")
    if val:
        L.append(f"- AI labels checked against {val['n_labelled']} hand-labelled reviews: accuracy "
                 f"{pct(val['complaint_accuracy'], 0)} (keyword baseline {pct(val['keyword_baseline_accuracy'], 0)}); "
                 f"sentiment agrees with stars on {pct(val['sentiment_vs_stars']['agreement_all'], 0)} of reviews "
                 f"({pct(val['sentiment_vs_stars']['agreement_non_neutral'], 0)} when the model isn't neutral).")
    else:
        L.append("- AI label quality: " + MISSING.format(step="export_labels + label 200 rows + evaluate"))
    L.append("")

    L.append("## Fix first (ranked by excess 1-2★ reviews vs marketplace average)")
    if sql:
        ff = fix_first_lines(sql)
        L += [f"- **States:** {ff['state']}", f"- **Categories:** {ff['category']}", f"- **Sellers:** {ff['seller']}"]
    else:
        L.append(MISSING.format(step="sql"))
    L.append("")

    L += ["## Recommendations",
          "1. **Make delivery promises honest in the worst states.** Pad estimated delivery dates where late rates "
          "are highest. A later date that is met beats an early date that is missed.",
          "2. **Seller SLA program.** Put the top excess-negative sellers on a late-rate target with a warning, "
          "then reduced visibility if they don't improve.",
          "3. **Recovery flow for late orders.** Proactive message + small voucher when an order passes its "
          "estimated date. Run it as an A/B test to measure the causal effect on repurchase (this analysis can't).",
          "4. **Packaging/QA checks** for the categories with most damaged/wrong-item complaints.",
          *(["5. **Stop selling what isn't in stock.** Most orders with no items are 'unavailable' or 'canceled': "
             "sync seller inventory and block listings that can't be fulfilled."] if uf else []), "",
          "## Caveats",
          "- Observational data: the differences are associations, not proof of cause (remote states, rarely "
          "re-bought categories and who writes comments are all confounders).",
          "- Repurchase is rare overall, so some complaint groups have wide confidence intervals.",
          "- Complaint types come from an LLM (Gemini free tier) prompted with category definitions, not a classifier "
          "trained on labelled data; see the validation numbers above. \"Never received\" reviews can be read as late "
          "or lost, which is the main source of disagreement with the hand labels.",
          ""]
    return "\n".join(L)


def slides(d: dict) -> str:
    sql, st, mo, val, th = d["sql"], d["stats"], d["model"], d["val"], d["themes"]
    L = ["# Slides outline (5 slides)", f"_Generated {date.today().isoformat()} from results/*.json_", ""]
    if sql and sql.get("is_sample_data"):
        L += ["> **SYNTHETIC sample data - numbers are fake.**", ""]

    L += ["## Slide 1 - The problem",
          "- Question: why do unhappy customers not come back, and what should we fix first?"]
    if sql:
        L += [f"- {sql['orders_total']:,} orders, {money(sql['revenue_total'])} revenue, "
              f"{sql['first_month'][:7]} to {sql['last_month'][:7]}",
              f"- Only {pct(sql['repeat_rate_overall'], 2)} of customers ever buy twice; "
              f"{pct(sql['negative_review_rate_overall'])} of reviews are 1-2★"]
    L += ["- Visual: monthly revenue line (results/sql/01_monthly_revenue.csv)", ""]

    L += ["## Slide 2 - What unhappy customers complain about"]
    if st:
        groups = [g for g in st["by_complaint_group"] if g["group"] in NICE and g["group"] not in
                  ("no_complaint", "no_comment", "no_review")]
        groups.sort(key=lambda g: -g["customers"])
        L += [f"- {NICE[g['group']]}: {g['customers']:,} first-time customers" for g in groups]
    if th and th.get("themes"):
        for cat, summ in th["themes"].items():
            lines = [ln.strip(" -*•\t") for ln in str(summ or "").splitlines() if ln.strip(" -*•\t")]
            if lines:
                L.append(f"- Local LLM theme example ({cat}): {lines[0][:140]}")
                break
    L += ["- Visual: complaint-type bar chart (dashboard, Complaints page)", ""]

    L += ["## Slide 3 - Complaints vs coming back"]
    if st:
        L += [f"- {line}" for line in complaint_lines(st, 3)]
        lv = st.get("late_vs_on_time")
        if lv:
            L.append(f"- Late first orders: {pct(lv['late']['rate'], 2)} return vs {pct(lv['on_time']['rate'], 2)} "
                     f"on time (Cohen's h {lv['cohens_h']:.2f}, {lv['effect_size_label']})")
    L += ["- Caveat on slide: correlation, not causation", ""]

    L += ["## Slide 4 - Fix first"]
    if sql:
        ff = fix_first_lines(sql)
        L += [f"- States: {ff['state']}", f"- Categories: {ff['category']}", f"- Sellers: {ff['seller']}"]
    L += ["- Visual: late rate by state bar chart", ""]

    L += ["## Slide 5 - Recommendations and confidence",
          "- Honest delivery estimates in worst states; seller late-rate SLA; late-order recovery A/B test"]
    if mo:
        L.append(f"- Model check: predicts 1-2★ on unseen months with AUC {mo['auc_test']:.2f} "
                 f"(lateness alone {mo['auc_test_lateness_only']:.2f})")
    if val:
        L.append(f"- AI label accuracy {pct(val['complaint_accuracy'], 0)} on {val['n_labelled']} hand-labelled reviews")
    L.append("")
    return "\n".join(L)


def readme_findings(d: dict) -> str:
    sql, st, mo, val = d["sql"], d["stats"], d["model"], d["val"]
    if not (sql and st):
        return "_Run the pipeline (`python run_all.py`) to fill this section with real numbers._"
    L = []
    if sql.get("is_sample_data"):
        L.append("> Built from SYNTHETIC sample data. Re-run on the Kaggle data for real findings.\n")
    L.append(f"- {pct(sql['late_rate_overall'])} of delivered orders arrive late; late orders average "
             f"{sql.get('avg_score_late', 0):.2f}★ vs {sql.get('avg_score_on_time', 0):.2f}★ on time.")
    lv = st.get("late_vs_on_time")
    if lv:
        L.append(f"- First-time customers with a late order come back within 180 days at {pct(lv['late']['rate'], 2)} "
                 f"vs {pct(lv['on_time']['rate'], 2)} ({pp(lv['diff_late_minus_on_time'], 2)}, 95% CI "
                 f"{pp(lv['ci_low'], 2)} to {pp(lv['ci_high'], 2)}).")
    for line in complaint_lines(st, 3):
        L.append(f"- {line}")
    uf = sql.get("unfulfilled_orders")
    if uf:
        L.append(f"- Never-fulfilled orders (mostly 'unavailable'/'canceled') get {pct(uf['negative_rate'])} 1-2★ reviews "
                 f"(avg {uf['avg_score']:.2f}★), about {uf['excess_negative_reviews']:,.0f} excess bad reviews.")
    ff = fix_first_lines(sql)
    L.append(f"- Fix first - states: {ff['state']}.")
    L.append(f"- Fix first - categories: {ff['category']}.")
    if mo:
        L.append(f"- 1-2★ review model: test AUC {mo['auc_test']:.2f} on months after {mo['train_until_month']}.")
    if val:
        L.append(f"- AI complaint labels: {pct(val['complaint_accuracy'], 0)} accuracy on {val['n_labelled']} "
                 f"hand-labelled reviews.")
    return "\n".join(L)


def update_readme(block: str) -> None:
    path = ROOT / "README.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    new = re.sub(r"(<!-- FINDINGS:START -->).*?(<!-- FINDINGS:END -->)",
                 lambda m: f"{m.group(1)}\n{block}\n{m.group(2)}", text, flags=re.S)
    path.write_text(new, encoding="utf-8")
    print("  updated README.md findings section")


def main() -> None:
    d = load()
    if not d["sql"]:
        raise SystemExit("results/sql_summary.json missing. Run: python run_all.py --steps sql")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "memo.md").write_text(memo(d), encoding="utf-8")
    (REPORTS_DIR / "slides_outline.md").write_text(slides(d), encoding="utf-8")
    print("  wrote reports/memo.md and reports/slides_outline.md")
    update_readme(readme_findings(d))


if __name__ == "__main__":
    main()
