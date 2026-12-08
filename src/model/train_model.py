"""Step 7 - Logistic regression: which orders end up with a 1-2 star review?

Target  : review_score <= 2
Features: days_late, freight_value, price, category, customer-seller distance (km), number of items
          (+ late_days = max(days_late, 0), because being 1 day early and 1 day late are not
          mirror images: only lateness hurts, so the model gets a "days past the promise" term)
Rows    : delivered orders that have a review and a known delivery date.
Split   : TIME-BASED. Train on the earlier ~80% of purchase months, test on the later months.
          A random split would leak future patterns into training and flatter the AUC.
Outputs : results/metrics.json (AUC, Brier score, calibration bins, top coefficients),
          results/calibration.png, results/coefficients.csv

All features are known when the order is delivered, i.e. before the review is written,
so there's no target leakage. Coefficients are associations, not causal effects.

Usage:
    python -m src.model.train_model
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.calibration import calibration_curve  # noqa: E402
from sklearn.compose import ColumnTransformer  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import brier_score_loss, roc_auc_score  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler  # noqa: E402

from src.common import RESULTS_DIR, connect, write_json  # noqa: E402

NUMERIC = ["days_late", "late_days", "n_items"]
LOG_NUMERIC = ["price", "freight_value", "distance_km"]  # right-skewed: log1p first
CATEGORICAL = ["category"]


def load() -> pd.DataFrame:
    con = connect(read_only=True)
    df = con.execute("""
        select
            o.order_id,
            o.purchase_month,
            o.days_late,
            o.items_freight          as freight_value,
            o.items_price            as price,
            o.main_category          as category,
            o.customer_seller_km     as distance_km,
            o.n_items,
            r.review_score
        from marts.fct_orders o
        join marts.fct_reviews r using (order_id)
        where o.order_status = 'delivered'
          and o.days_late is not null
          and o.n_items > 0
    """).df()
    con.close()
    df["late_days"] = df["days_late"].clip(lower=0)
    df["y"] = (df["review_score"] <= 2).astype(int)
    df["purchase_month"] = pd.to_datetime(df["purchase_month"])
    return df


def time_split(df: pd.DataFrame, train_share: float = 0.8):
    months = np.sort(df["purchase_month"].unique())
    # cutoff = first month where the cumulative share of rows passes train_share
    counts = df.groupby("purchase_month").size().reindex(months).cumsum() / len(df)
    cutoff = counts[counts >= train_share].index[0]
    train, test = df[df["purchase_month"] <= cutoff], df[df["purchase_month"] > cutoff]
    if test.empty:  # tiny datasets
        cutoff = months[-2]
        train, test = df[df["purchase_month"] <= cutoff], df[df["purchase_month"] > cutoff]
    return train, test, pd.Timestamp(cutoff)


def build_pipeline() -> Pipeline:
    pre = ColumnTransformer([
        ("num", Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), NUMERIC),
        ("log", Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("log1p", FunctionTransformer(lambda x: np.log1p(np.clip(x, 0, None)), feature_names_out="one-to-one")),
            ("scale", StandardScaler()),
        ]), LOG_NUMERIC),
        ("cat", Pipeline([
            ("impute", SimpleImputer(strategy="constant", fill_value="unknown")),
            ("onehot", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=50)),
        ]), CATEGORICAL),
    ])
    return Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=2000))])


def main() -> None:
    df = load()
    train, test, cutoff = time_split(df)
    X_cols = NUMERIC + LOG_NUMERIC + CATEGORICAL
    print(f"Rows: {len(df):,} | train {len(train):,} (<= {cutoff:%Y-%m}) | test {len(test):,} (later months)")
    print(f"Share of 1-2 star reviews: train {train['y'].mean():.1%}, test {test['y'].mean():.1%}")

    model = build_pipeline().fit(train[X_cols], train["y"])
    p_train = model.predict_proba(train[X_cols])[:, 1]
    p_test = model.predict_proba(test[X_cols])[:, 1]
    auc_train, auc_test = roc_auc_score(train["y"], p_train), roc_auc_score(test["y"], p_test)
    brier = brier_score_loss(test["y"], p_test)
    brier_base = brier_score_loss(test["y"], np.full(len(test), train["y"].mean()))

    # simple baseline: lateness alone
    base = build_pipeline()
    base.set_params(pre__cat="drop", pre__log="drop")
    base.fit(train[X_cols], train["y"])
    auc_late_only = roc_auc_score(test["y"], base.predict_proba(test[X_cols])[:, 1])

    print(f"AUC  train {auc_train:.3f} | test {auc_test:.3f} | lateness-only baseline (test) {auc_late_only:.3f}")
    print(f"Brier (test) {brier:.4f} vs constant-rate baseline {brier_base:.4f}")

    # calibration
    n_bins = 10 if len(test) >= 1000 else 5
    frac_pos, mean_pred = calibration_curve(test["y"], p_test, n_bins=n_bins, strategy="quantile")
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.plot([0, 1], [0, 1], linestyle="--", color="grey", label="perfectly calibrated")
    ax.plot(mean_pred, frac_pos, marker="o", label=f"logistic regression (test AUC {auc_test:.2f})")
    ax.set_xlabel("Predicted probability of a 1-2 star review")
    ax.set_ylabel("Observed share of 1-2 star reviews")
    ax.set_title(f"Calibration on later months (after {cutoff:%Y-%m})")
    lim = max(0.05, float(max(mean_pred.max(), frac_pos.max())) * 1.1)
    ax.set_xlim(0, lim)
    ax.set_ylim(0, lim)
    ax.legend(loc="upper left")
    fig.tight_layout()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(RESULTS_DIR / "calibration.png", dpi=150)
    plt.close(fig)
    print("  wrote results/calibration.png")

    # coefficients (on standardized numeric features -> comparable magnitudes)
    names = model.named_steps["pre"].get_feature_names_out()
    coefs = pd.DataFrame({"feature": names, "coef": model.named_steps["clf"].coef_[0]})
    coefs["odds_ratio"] = np.exp(coefs["coef"])
    coefs = coefs.reindex(coefs["coef"].abs().sort_values(ascending=False).index)
    coefs.to_csv(RESULTS_DIR / "coefficients.csv", index=False)
    print("\nTop coefficients (numeric features standardized; odds ratio per 1 SD):")
    print(coefs.head(10).to_string(index=False, float_format="{:.3f}".format))

    write_json(RESULTS_DIR / "metrics.json", {
        "target": "review_score <= 2",
        "n_rows": len(df), "n_train": len(train), "n_test": len(test),
        "train_until_month": cutoff.strftime("%Y-%m"),
        "positive_rate_train": train["y"].mean(), "positive_rate_test": test["y"].mean(),
        "auc_train": auc_train, "auc_test": auc_test, "auc_test_lateness_only": auc_late_only,
        "brier_test": brier, "brier_test_constant_baseline": brier_base,
        "calibration": {"mean_predicted": mean_pred.tolist(), "observed": frac_pos.tolist()},
        "top_coefficients": coefs.head(10).to_dict("records"),
        "features": X_cols,
    })


if __name__ == "__main__":
    main()
