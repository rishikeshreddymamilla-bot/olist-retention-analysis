"""Step 5b - Measure how good the AI labels are, using your hand labels.

Reads data/labels/to_label.csv (rows where you filled `my_label`) and compares them with
the AI complaint_type. Outputs:
  * accuracy, per-class precision / recall / F1 (and the same for the keyword baseline)
  * results/confusion_matrix.png
  * sentiment vs star rating agreement on ALL AI-scored reviews
      (1-2 stars = negative, 4-5 = positive, 3 stars excluded)
  * the main failure patterns, with example comments
  * results/ai_validation.json

Usage:
    python -m src.validation.evaluate_labels
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import ConfusionMatrixDisplay, accuracy_score, classification_report, confusion_matrix  # noqa: E402

from src.common import ALL_LABELS, LABELS_DIR, RESULTS_DIR, connect, read_labels_csv, write_json  # noqa: E402

LABEL_FILE = LABELS_DIR / "to_label.csv"


def short(t: str, n: int = 140) -> str:
    t = str(t).replace("\n", " ")
    return t if len(t) <= n else t[: n - 1] + "…"


def labels_filled() -> pd.DataFrame | None:
    if not LABEL_FILE.exists():
        return None
    lab = read_labels_csv(LABEL_FILE)
    if "my_label" not in lab.columns:
        raise SystemExit(f"No my_label column found in {LABEL_FILE}. Columns: {list(lab.columns)}")
    lab["my_label"] = lab["my_label"].astype(str).str.strip().str.lower()
    lab = lab[lab["my_label"] != ""]
    return lab if len(lab) else None


def main() -> None:
    lab = labels_filled()
    if lab is None:
        print(f"SKIP: no hand labels yet. Fill the my_label column in {LABEL_FILE} first "
              f"(created by: python -m src.validation.export_labels).")
        return

    bad = sorted(set(lab["my_label"]) - set(ALL_LABELS))
    if bad:
        raise SystemExit(f"Unknown labels in my_label: {bad}. Allowed: {ALL_LABELS}")

    con = connect(read_only=True)
    ai = con.execute(
        "select order_id, review_score, text, sentiment_label, complaint_type, keyword_complaint_type, ai_backend "
        "from ai.review_ai"
    ).df()
    con.close()

    df = lab[["order_id", "my_label"]].merge(ai, on="order_id", how="inner")
    if len(df) < len(lab):
        print(f"WARNING: {len(lab) - len(df)} labelled rows were not found in ai.review_ai (re-exported data?)")
    y_true, y_pred, y_kw = df["my_label"], df["complaint_type"].fillna("missing"), df["keyword_complaint_type"]
    present = [l for l in ALL_LABELS if l in set(y_true) | set(y_pred)]

    acc = accuracy_score(y_true, y_pred)
    acc_kw = accuracy_score(y_true, y_kw)
    rep = classification_report(y_true, y_pred, labels=present, zero_division=0, output_dict=True)
    print(f"\nHand-labelled reviews: {len(df)}   (AI backend: {df['ai_backend'].iloc[0]})")
    print(f"AI complaint accuracy:      {acc:.1%}")
    print(f"Keyword baseline accuracy:  {acc_kw:.1%}\n")
    print(classification_report(y_true, y_pred, labels=present, zero_division=0))

    cm = confusion_matrix(y_true, y_pred, labels=present)
    fig, ax = plt.subplots(figsize=(8, 7))
    ConfusionMatrixDisplay(cm, display_labels=present).plot(ax=ax, cmap="Blues", xticks_rotation=45, colorbar=False)
    ax.set_title(f"AI complaint type vs my labels (n={len(df)}, accuracy {acc:.0%})")
    fig.tight_layout()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(RESULTS_DIR / "confusion_matrix.png", dpi=150)
    plt.close(fig)
    print("  wrote results/confusion_matrix.png")

    # ---- failure patterns: most frequent (true -> predicted) mistakes, with examples
    errors = df[y_true != y_pred]
    patterns = []
    if len(errors):
        top_pairs = errors.groupby(["my_label", "complaint_type"]).size().sort_values(ascending=False).head(5)
        print("\nMain failure patterns (true -> AI predicted):")
        for (t, pr), n in top_pairs.items():
            ex = errors[(errors["my_label"] == t) & (errors["complaint_type"] == pr)]["text"].head(2).map(short).tolist()
            patterns.append({"true": t, "predicted": pr, "count": int(n), "examples": ex})
            print(f"  {t} -> {pr}: {n}")
            for e in ex:
                print(f"      \"{e}\"")

    # ---- sentiment vs stars on every AI-scored review
    s = ai[ai["review_score"] != 3].copy()
    s["star_sentiment"] = s["review_score"].map(lambda x: "negative" if x <= 2 else "positive")
    polar = s[s["sentiment_label"].isin(["negative", "positive"])]
    agree_polar = (polar["sentiment_label"] == polar["star_sentiment"]).mean() if len(polar) else None
    agree_all = (s["sentiment_label"] == s["star_sentiment"]).mean() if len(s) else None
    crosstab = pd.crosstab(s["review_score"], s["sentiment_label"])
    print(f"\nSentiment vs stars (n={len(s):,}, 3-star reviews excluded)")
    print(f"  agreement counting 'neutral' as wrong: {agree_all:.1%}")
    if agree_polar is not None:
        print(f"  agreement among non-neutral predictions: {agree_polar:.1%}")
    print(crosstab.to_string())
    five_neg = s[(s["review_score"] == 5) & (s["sentiment_label"] == "negative")]
    one_pos = s[(s["review_score"] == 1) & (s["sentiment_label"] == "positive")]
    print(f"\n  5-star but negative text: {len(five_neg)}   1-star but positive text: {len(one_pos)}")
    for t in five_neg["text"].head(2):
        print(f"      5★ neg: \"{short(t)}\"")
    for t in one_pos["text"].head(2):
        print(f"      1★ pos: \"{short(t)}\"")

    write_json(RESULTS_DIR / "ai_validation.json", {
        "n_labelled": len(df),
        "ai_backend": df["ai_backend"].iloc[0],
        "complaint_accuracy": acc,
        "keyword_baseline_accuracy": acc_kw,
        "per_class": {k: v for k, v in rep.items() if k in present},
        "macro_f1": rep["macro avg"]["f1-score"],
        "failure_patterns": patterns,
        "sentiment_vs_stars": {
            "n": len(s),
            "agreement_all": agree_all,
            "agreement_non_neutral": agree_polar,
            "five_star_negative": len(five_neg),
            "one_star_positive": len(one_pos),
            "crosstab": crosstab.to_dict(),
        },
    })


if __name__ == "__main__":
    main()
