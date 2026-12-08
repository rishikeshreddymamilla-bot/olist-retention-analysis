"""Shared paths and helpers used by every step of the pipeline.

All paths are resolved relative to the project root so the scripts work the same
on Windows and Mac, no matter which folder you run them from (as long as you use
`python -m src.<package>.<module>` from the project root, or run_all.py).
"""
from __future__ import annotations

import json
import math
import os
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SAMPLE_RAW_DIR = DATA_DIR / "sample_raw"
AI_DIR = DATA_DIR / "ai"
LABELS_DIR = DATA_DIR / "labels"

DB_PATH = Path(os.environ.get("OLIST_DUCKDB_PATH", str(DATA_DIR / "olist.duckdb"))).resolve()

SQL_DIR = ROOT / "sql"
DBT_DIR = ROOT / "dbt_olist"
RESULTS_DIR = ROOT / "results"
SQL_RESULTS_DIR = RESULTS_DIR / "sql"
REPORTS_DIR = ROOT / "reports"

COMPLAINT_TYPES = [
    "late_delivery",
    "damaged_wrong_item",
    "missing_item",
    "seller_communication",
    "other",
]
ALL_LABELS = COMPLAINT_TYPES + ["no_complaint"]


def ensure_dirs() -> None:
    for d in (DATA_DIR, RAW_DIR, AI_DIR, LABELS_DIR, RESULTS_DIR, SQL_RESULTS_DIR, REPORTS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def connect(read_only: bool = False):
    """Open the DuckDB warehouse. Import is local so light scripts start fast."""
    import duckdb

    ensure_dirs()
    if read_only and not DB_PATH.exists():
        raise FileNotFoundError(
            f"{DB_PATH} does not exist yet. Run `python run_all.py --steps load,dbt` first."
        )
    return duckdb.connect(str(DB_PATH), read_only=read_only)


def table_exists(con, schema: str, table: str) -> bool:
    row = con.execute(
        """
        select count(*) from information_schema.tables
        where table_schema = ? and table_name = ?
        """,
        [schema, table],
    ).fetchone()
    return bool(row and row[0] > 0)


def _to_jsonable(obj):
    """Convert numpy / pandas / datetime values so json.dump never crashes."""
    try:
        import numpy as np
        import pandas as pd
    except ImportError:  # pragma: no cover
        np = None
        pd = None

    if isinstance(obj, dict):
        return {str(k): _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if np is not None:
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            obj = float(obj)
        if isinstance(obj, np.bool_):
            return bool(obj)
        if isinstance(obj, np.ndarray):
            return [_to_jsonable(v) for v in obj.tolist()]
    if pd is not None and isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_to_jsonable(obj), f, indent=2, ensure_ascii=False)
    print(f"  wrote {path.relative_to(ROOT)}")


def read_labels_csv(path: Path):
    """Read the hand-label CSV robustly: Excel may re-save it as cp1252 and/or with ';' separators."""
    import pandas as pd

    kwargs = dict(dtype={"order_id": str}, keep_default_na=False, sep=None, engine="python")
    try:
        return pd.read_csv(path, encoding="utf-8-sig", **kwargs)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="cp1252", **kwargs)


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)
