"""Step 1 - Load the 9 Olist CSVs into DuckDB (schema `raw`).

Every column is loaded as text (VARCHAR) on purpose: type casting, renaming and
cleaning happen in the dbt staging models, where they are visible and tested.

Usage (from the project root):
    python -m src.load.load_raw                   # reads data/raw/
    python -m src.load.load_raw --raw-dir data/sample_raw
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.common import DB_PATH, RAW_DIR, ROOT, connect

# raw table name -> Kaggle file name
FILES = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "product_category_name_translation": "product_category_name_translation.csv",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw-dir", default=str(RAW_DIR), help="Folder with the 9 CSV files")
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    if not raw_dir.is_absolute():
        raw_dir = (ROOT / raw_dir).resolve()

    missing = [f for f in FILES.values() if not (raw_dir / f).exists()]
    if missing:
        print(f"ERROR: missing files in {raw_dir}:")
        for f in missing:
            print(f"   - {f}")
        print(
            "\nDownload the dataset from https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce,\n"
            "unzip it, and put all 9 CSV files directly inside data/raw/ (no sub-folder).\n"
            "To test the pipeline without Kaggle: python tools/make_sample_data.py, then\n"
            "python run_all.py --sample"
        )
        sys.exit(1)

    con = connect()
    con.execute("create schema if not exists raw")
    print(f"Loading CSVs from {raw_dir} into {DB_PATH}")

    for table, fname in FILES.items():
        t0 = time.time()
        # utf-8-sig strips the byte-order mark that some of the Olist files start with.
        # keep_default_na=False stops pandas from turning strings like "NA" into missing values.
        df = pd.read_csv(
            raw_dir / fname,
            dtype=str,
            encoding="utf-8-sig",
            keep_default_na=False,
            na_values=[""],
        )
        df.columns = [c.strip().lower() for c in df.columns]
        con.register("df_tmp", df)
        con.execute(f"create or replace table raw.{table} as select * from df_tmp")
        con.unregister("df_tmp")
        print(f"  raw.{table:<36} {len(df):>9,} rows  ({time.time() - t0:.1f}s)")

    is_sample = raw_dir.name == "sample_raw"
    con.execute(
        "create or replace table raw._load_meta as select ? as source_dir, ? as loaded_at, ? as is_sample",
        [str(raw_dir), datetime.now().isoformat(timespec="seconds"), is_sample],
    )
    con.close()
    if is_sample:
        print("\nNOTE: you loaded SYNTHETIC sample data. Results are not real Olist findings.")
    print("Load complete.")


if __name__ == "__main__":
    main()
