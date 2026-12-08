"""Step 6 - Statistics: does a bad experience go with customers not coming back?

Unit of analysis: each customer's FIRST valid order (customer_order_seq = 1) that has a
full follow-up window (has_followup). Outcome: repurchase_180d = the same person bought
again within 180 days. Using only first orders keeps one row per person (independent
observations) and asks a clean question: "after this first experience, did they return?"

Tests
  1. Chi-square test of independence: complaint group x repurchase_180d
       a) across all groups (5 complaint types + no_complaint)
       b) across the 5 complaint types only (do complaint types differ from each other?)
     Effect size: Cramer's V. Each group's repeat rate vs no_complaint with a 95% Newcombe CI.
  2. Late vs on-time delivery: difference in repeat rate with a 95% CI (Newcombe hybrid
     score interval, which behaves well for small proportions like ~3%), a two-proportion
     z-test, and Cohen's h as effect size.

IMPORTANT - correlation, not causation.
  These tests show whether repurchase rates DIFFER between groups. They do not prove that
  late delivery or a complaint CAUSES people not to return. Confounders are likely, for
  example: remote states get both slower delivery and fewer repeat purchases for other
  reasons (income, fewer sellers nearby); some categories (furniture) are bought rarely
  no matter what; people who write comments differ from people who don't. Treat the
  numbers as "where to look", and confirm with an experiment (e.g. a voucher A/B test
  for customers who got a late order) before claiming an effect.

Usage:
    python -m src.stats.stats_tests
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

from src.ai.keywords import keyword_label
from src.common import COMPLAINT_TYPES, RESULTS_DIR, connect, table_exists, write_json

Z = stats.norm.ppf(0.975)


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + Z**2 / n
    centre = (p + Z**2 / (2 * n)) / denom
    half = Z * math.sqrt(p * (1 - p) / n + Z**2 / (4 * n**2)) / denom
    return centre - half, centre + half


def newcombe_diff(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Difference p1 - p2 with the Newcombe (method 10) 95% CI."""
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1)
    l2, u2 = wilson(k2, n2)
    d = p1 - p2
    lo = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return d, lo, hi


def two_prop_z(k1, n1, k2, n2) -> tuple[float, float]:
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return float("nan"), float("nan")
    z = (k1 / n1 - k2 / n2) / se
    return z, 2 * (1 - stats.norm.cdf(abs(z)))


def cohens_h(p1: float, p2: float) -> float:
    return 2 * math.asin(math.sqrt(p1)) - 2 * math.asin(math.sqrt(p2))


def cramers_v(table: np.ndarray, chi2: float) -> float:
    n = table.sum()
    r, c = table.shape
    return math.sqrt(chi2 / (n * (min(r, c) - 1))) if n and min(r, c) > 1 else float("nan")


def chi_square(df: pd.DataFrame, group_col: str, groups: list[str]) -> dict:
    sub = df[df[group_col].isin(groups)]
    table = pd.crosstab(sub[group_col], sub["repurchase_180d"]).reindex(columns=[False, True], fill_value=0)
    table = table[(table.sum(axis=1) > 0)]
    if table.shape[0] < 2:
        return {"error": "fewer than 2 groups with data"}
    chi2, p, dof, expected = stats.chi2_contingency(table.values)
    return {
        "groups": table.index.tolist(),
        "n": int(table.values.sum()),
        "chi2": chi2,
        "dof": int(dof),
        "p_value": p,
        "cramers_v": cramers_v(table.values, chi2),
        "min_expected_count": float(expected.min()),
        "warning": "some expected counts < 5; interpret with care" if expected.min() < 5 else None,
    }


def load_data() -> tuple[pd.DataFrame, str]:
    con = connect(read_only=True)
    has_ai = table_exists(con, "ai", "review_ai")
    ai_cols = ", a.complaint_type" if has_ai else ""
    ai_join = "left join ai.review_ai a on a.order_id = o.order_id" if has_ai else ""
    df = con.execute(f"""
        select
            o.order_id, o.customer_unique_id, o.customer_state, o.delivered_late, o.days_late,
            o.repurchase_180d, r.review_score, r.has_comment, r.comment_text {ai_cols}
        from marts.fct_orders o
        left join marts.fct_reviews r on r.order_id = o.order_id
        {ai_join}
        where o.customer_order_seq = 1
          and o.has_followup
    """).df()
    con.close()

    if has_ai and df["complaint_type"].notna().any():
        source = "ai"
    else:
        source = "keyword_fallback"
        print("NOTE: ai.review_ai not found - using keyword rules for complaint types.")
        df["complaint_type"] = None
        mask = df["has_comment"].fillna(False).astype(bool)
        df.loc[mask, "complaint_type"] = df.loc[mask, "comment_text"].map(keyword_label)
        df.loc[mask & (df["review_score"] >= 4), "complaint_type"] = "no_complaint"

    # Orders without a comment (or without AI coverage, e.g. after --limit) get their own groups
    df["complaint_group"] = df["complaint_type"]
    df.loc[df["complaint_group"].isna() & df["review_score"].notna(), "complaint_group"] = "no_comment"
    df.loc[df["review_score"].isna(), "complaint_group"] = "no_review"
    df["repurchase_180d"] = df["repurchase_180d"].astype(bool)
    return df, source


def main() -> None:
    df, source = load_data()
    n = len(df)
    base_rate = df["repurchase_180d"].mean()
    print(f"First orders with 180-day follow-up: {n:,}   overall 180-day repurchase rate: {base_rate:.2%}")
    print(f"Complaint labels from: {source}\n")

    # ---------- 1. complaint type vs repurchase
    rates = (df.groupby("complaint_group")["repurchase_180d"].agg(["sum", "count"])
               .rename(columns={"sum": "repurchasers", "count": "customers"}))
    ref = rates.loc["no_complaint"] if "no_complaint" in rates.index else None
    rows = []
    for g, r in rates.iterrows():
        k, m = int(r["repurchasers"]), int(r["customers"])
        lo, hi = wilson(k, m)
        row = {"group": g, "customers": m, "repurchasers": k, "repurchase_rate": k / m, "ci_low": lo, "ci_high": hi}
        if ref is not None and g != "no_complaint":
            d, dlo, dhi = newcombe_diff(k, m, int(ref["repurchasers"]), int(ref["customers"]))
            rr = (k / m) / (ref["repurchasers"] / ref["customers"]) if ref["repurchasers"] else float("nan")
            row.update({"diff_vs_no_complaint": d, "diff_ci_low": dlo, "diff_ci_high": dhi, "relative_rate": rr})
        rows.append(row)
    by_group = pd.DataFrame(rows).sort_values("customers", ascending=False)
    with pd.option_context("display.width", 160, "display.float_format", "{:.4f}".format):
        print(by_group.to_string(index=False))

    chi_all = chi_square(df, "complaint_group", COMPLAINT_TYPES + ["no_complaint"])
    chi_types = chi_square(df, "complaint_group", COMPLAINT_TYPES)
    print(f"\nChi-square, complaint types + no_complaint: {fmt_chi(chi_all)}")
    print(f"Chi-square, complaint types only:           {fmt_chi(chi_types)}")

    # ---------- 2. late vs on-time
    d = df[df["delivered_late"].notna()]
    late, ontime = d[d["delivered_late"] == True], d[d["delivered_late"] == False]  # noqa: E712
    k1, n1 = int(late["repurchase_180d"].sum()), len(late)
    k2, n2 = int(ontime["repurchase_180d"].sum()), len(ontime)
    late_res = {}
    if n1 and n2:
        diff, lo, hi = newcombe_diff(k1, n1, k2, n2)
        z, p = two_prop_z(k1, n1, k2, n2)
        h = cohens_h(k1 / n1, k2 / n2)
        late_res = {
            "late": {"customers": n1, "repurchasers": k1, "rate": k1 / n1},
            "on_time": {"customers": n2, "repurchasers": k2, "rate": k2 / n2},
            "diff_late_minus_on_time": diff, "ci_low": lo, "ci_high": hi,
            "relative_rate": (k1 / n1) / (k2 / n2) if k2 else None,
            "z": z, "p_value": p, "cohens_h": h,
            "effect_size_label": label_h(h),
            "avg_review_score_late": late["review_score"].mean(),
            "avg_review_score_on_time": ontime["review_score"].mean(),
        }
        print("\nLate vs on-time (first orders, 180-day repurchase)")
        print(f"  late:    {k1:,}/{n1:,} = {k1/n1:.2%}")
        print(f"  on time: {k2:,}/{n2:,} = {k2/n2:.2%}")
        print(f"  difference: {diff*100:+.2f} pp  (95% CI {lo*100:+.2f} to {hi*100:+.2f} pp), p = {p:.3g}")
        print(f"  Cohen's h = {h:.3f} ({label_h(h)})")
        print("  Reminder: correlation, not causation (see the docstring at the top of this file).")

    write_json(RESULTS_DIR / "stats.json", {
        "unit": "customer first order with 180-day follow-up",
        "n_customers": n,
        "overall_repurchase_rate_180d": base_rate,
        "complaint_label_source": source,
        "by_complaint_group": by_group.to_dict("records"),
        "chi_square_all_groups": chi_all,
        "chi_square_complaint_types_only": chi_types,
        "late_vs_on_time": late_res,
        "caveat": "Observational data: differences are associations, not causal effects.",
    })


def fmt_chi(c: dict) -> str:
    if "error" in c:
        return c["error"]
    s = f"chi2={c['chi2']:.2f}, dof={c['dof']}, p={c['p_value']:.3g}, Cramer's V={c['cramers_v']:.3f}, n={c['n']:,}"
    return s + (f"  [{c['warning']}]" if c["warning"] else "")


def label_h(h: float) -> str:
    a = abs(h)
    return "negligible" if a < 0.2 else "small" if a < 0.5 else "medium" if a < 0.8 else "large"


if __name__ == "__main__":
    main()
