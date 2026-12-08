"""Step 5a - Export 200 reviews for you to label by hand (the "ground truth" for the AI).

Writes data/labels/to_label.csv with an empty `my_label` column. The AI's own
predictions are NOT in the file on purpose, so they can't bias your labels.

Sampling: by default half of the rows come from unhappy reviews (1-3 stars or negative
sentiment) and half from the rest, both chosen at random. Plain random sampling
would give ~60% happy reviews and too few complaints to measure per-class
precision/recall. Use --unhappy-share 0 for a purely random sample.

Allowed values for my_label (one per row):
    late_delivery         the order is late / has not arrived yet
    damaged_wrong_item    broken, defective, wrong product/colour/size, fake
    missing_item          some items missing, incomplete order
    seller_communication  seller/support doesn't answer, bad service
    other                 unhappy, but none of the above (quality, price, ...)
    no_complaint          praise or neutral, nothing to complain about

Usage:
    python -m src.validation.export_labels           # refuses to overwrite labels you already filled
    python -m src.validation.export_labels --force   # overwrite
"""
from __future__ import annotations

import argparse

import pandas as pd

from src.common import ALL_LABELS, LABELS_DIR, connect, read_labels_csv, table_exists

OUT = LABELS_DIR / "to_label.csv"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--unhappy-share", type=float, default=0.5)
    p.add_argument("--seed", type=int, default=2024)
    p.add_argument("--force", action="store_true")
    args = p.parse_args()

    if OUT.exists() and not args.force:
        existing = read_labels_csv(OUT)
        filled = (existing.get("my_label", pd.Series(dtype=str)).astype(str).str.strip() != "").sum()
        if filled:
            print(f"SKIP: {OUT} already has {filled} labels. Use --force to overwrite (you'd lose them).")
            return

    con = connect(read_only=True)
    if not table_exists(con, "ai", "review_ai"):
        raise SystemExit("ai.review_ai not found. Run the AI step first.")
    df = con.execute("select order_id, review_score, text as comment_text, is_unhappy from ai.review_ai").df()
    con.close()

    n_unhappy = int(round(args.n * args.unhappy_share))
    unhappy, happy = df[df["is_unhappy"]], df[~df["is_unhappy"]]
    if args.unhappy_share > 0:
        a = unhappy.sample(n=min(n_unhappy, len(unhappy)), random_state=args.seed)
        b = happy.sample(n=min(args.n - len(a), len(happy)), random_state=args.seed)
        sample = pd.concat([a, b])
    else:
        sample = df.sample(n=min(args.n, len(df)), random_state=args.seed)
    sample = sample.sample(frac=1, random_state=args.seed)  # shuffle so groups are mixed
    sample = sample[["order_id", "review_score", "comment_text"]].assign(my_label="")

    LABELS_DIR.mkdir(parents=True, exist_ok=True)
    sample.to_csv(OUT, index=False, encoding="utf-8-sig")  # -sig so Excel shows accents correctly
    print(f"Wrote {len(sample)} rows to {OUT}")
    print("Fill the my_label column with one of:", ", ".join(ALL_LABELS))
    print("Then run: python -m src.validation.evaluate_labels")


if __name__ == "__main__":
    main()
