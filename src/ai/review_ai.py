"""Step 4 - Local AI on review comments: multilingual sentiment + zero-shot complaint tagging.

Models (free, run on CPU, downloaded once from Hugging Face into your cache, no API key):
  sentiment : cardiffnlp/twitter-xlm-roberta-base-sentiment   (negative / neutral / positive)
  zero-shot : MoritzLaurer/mDeBERTa-v3-base-mnli-xnli         (complaint type)

How it decides the final `complaint_type`:
  * Only "unhappy" comments get a complaint type: review_score <= 3 OR sentiment = negative.
    Happy comments are `no_complaint` (they praise, they don't complain).
  * Zero-shot scores each of 4 complaint descriptions independently (multi_label=True).
    The best one wins if its score >= --other-threshold (default 0.5), otherwise `other`.
  * Zero-shot runs only on unhappy comments by default because it is the slow part
    (one model pass per label). Use --zeroshot-all to tag every comment.

Caching: results are saved to data/ai/cache_*.parquet keyed by order_id + a hash of the
text, every few batches. Re-running only processes new/changed comments, and an
interrupted run (Ctrl+C) resumes where it stopped.

Output: data/ai/review_ai.parquet, loaded into DuckDB as ai.review_ai plus a view
ai.reviews_enriched (fct_reviews + AI columns).

Usage:
    python -m src.ai.review_ai --limit 500          # quick test on 500 random comments
    python -m src.ai.review_ai                      # everything (see README for timing)
    python -m src.ai.review_ai --backend keyword    # no models, seconds, for pipeline tests
    python -m src.ai.review_ai --zeroshot-backend gemini   # local sentiment + Gemini complaint tags
                                                           # (needs GEMINI_API_KEY, see gemini_client.py)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time
from datetime import datetime

import pandas as pd
from tqdm import tqdm

from src.ai.keywords import keyword_label, keyword_sentiment
from src.common import AI_DIR, connect, table_exists

SENTIMENT_MODEL = "cardiffnlp/twitter-xlm-roberta-base-sentiment"
ZEROSHOT_MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"

# Label key -> English description used in the NLI hypothesis. The multilingual NLI model
# compares a Portuguese premise with an English hypothesis, which works well in practice.
LABEL_DESCRIPTIONS = {
    "late_delivery": "late delivery or a delay in receiving the order",
    "damaged_wrong_item": "a damaged, defective or wrong product",
    "missing_item": "missing items or an incomplete order",
    "seller_communication": "bad seller communication or customer service",
}
HYPOTHESIS_TEMPLATE = "This customer review complains about {}."
MAX_CHARS = 600            # long comments are cut; the first 600 chars carry the complaint
CHECKPOINT_EVERY = 10      # batches between cache saves

OUTPUT = AI_DIR / "review_ai.parquet"


def text_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:16]


def cache_path(kind: str, backend: str):
    return AI_DIR / f"cache_{kind}_{backend}.parquet"


def load_cache(kind: str, backend: str) -> pd.DataFrame:
    p = cache_path(kind, backend)
    if p.exists():
        return pd.read_parquet(p)
    return pd.DataFrame()


def save_cache(df: pd.DataFrame, kind: str, backend: str) -> None:
    AI_DIR.mkdir(parents=True, exist_ok=True)
    tmp = cache_path(kind, backend).with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, cache_path(kind, backend))  # atomic: a crash never leaves a half-written cache


def fetch_reviews(limit: int | None, seed: int) -> pd.DataFrame:
    con = connect(read_only=True)
    df = con.execute(
        """
        select order_id, review_id, review_score, comment_text
        from marts.fct_reviews
        where has_comment and length(trim(comment_text)) >= 3
        order by order_id
        """
    ).df()
    con.close()
    if limit and limit < len(df):
        df = df.sample(n=limit, random_state=seed).sort_values("order_id")
    df["text"] = df["comment_text"].str.replace(r"\s+", " ", regex=True).str.strip().str[:MAX_CHARS]
    df["text_hash"] = df["text"].map(text_hash)
    return df.reset_index(drop=True)


def todo_rows(df: pd.DataFrame, cache: pd.DataFrame) -> pd.DataFrame:
    if cache.empty:
        return df
    done = set(zip(cache["order_id"], cache["text_hash"]))
    mask = [(o, h) not in done for o, h in zip(df["order_id"], df["text_hash"])]
    return df[mask]


def batches(df: pd.DataFrame, size: int):
    for i in range(0, len(df), size):
        yield df.iloc[i : i + size]


# ---------------------------------------------------------------- sentiment
def _norm_sent_label(label: str) -> str:
    label = label.lower()
    return {"label_0": "negative", "label_1": "neutral", "label_2": "positive"}.get(label, label)


def run_sentiment(todo: pd.DataFrame, cache: pd.DataFrame, backend: str, batch_size: int) -> pd.DataFrame:
    if todo.empty:
        print("  sentiment: everything already cached")
        return cache
    print(f"  sentiment: {len(todo):,} comments to score ({backend})")
    clf = None
    if backend == "hf":
        from transformers import pipeline

        print(f"  loading {SENTIMENT_MODEL} (first run downloads ~1.1 GB)...")
        # use_fast=False: the slow sentencepiece tokenizer avoids a protobuf version clash on some installs
        clf = pipeline("text-classification", model=SENTIMENT_MODEL, device=-1, use_fast=False)

    new_rows, n_batches = [], 0
    try:
        for chunk in tqdm(list(batches(todo, batch_size)), desc="sentiment", unit="batch"):
            texts = chunk["text"].tolist()
            if backend == "hf":
                outs = clf(texts, batch_size=batch_size, truncation=True, max_length=256, top_k=None)
                probs = [{_norm_sent_label(d["label"]): float(d["score"]) for d in o} for o in outs]
            else:
                probs = [keyword_sentiment(t)[1] for t in texts]
            for (_, row), p in zip(chunk.iterrows(), probs):
                label = max(p, key=p.get)
                new_rows.append({
                    "order_id": row["order_id"], "text_hash": row["text_hash"],
                    "sentiment_label": label, "sentiment_score": p[label],
                    "sent_negative": p.get("negative"), "sent_neutral": p.get("neutral"),
                    "sent_positive": p.get("positive"),
                })
            n_batches += 1
            if n_batches % CHECKPOINT_EVERY == 0:
                cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
                save_cache(cache, "sentiment", backend)
                new_rows = []
    except KeyboardInterrupt:
        print("\n  interrupted - saving progress, re-run to resume")
        cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
        save_cache(cache, "sentiment", backend)
        sys.exit(130)
    cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
    cache = cache.drop_duplicates(["order_id", "text_hash"], keep="last")
    save_cache(cache, "sentiment", backend)
    return cache


# ---------------------------------------------------------------- zero-shot
def run_zeroshot(todo: pd.DataFrame, cache: pd.DataFrame, backend: str, batch_size: int) -> pd.DataFrame:
    if todo.empty:
        print("  zero-shot: everything already cached")
        return cache
    print(f"  zero-shot: {len(todo):,} comments to tag ({backend})")
    keys = list(LABEL_DESCRIPTIONS)
    desc_to_key = {v: k for k, v in LABEL_DESCRIPTIONS.items()}
    zs = None
    if backend == "hf":
        from transformers import pipeline

        print(f"  loading {ZEROSHOT_MODEL} (first run downloads ~1.1 GB)...")
        zs = pipeline("zero-shot-classification", model=ZEROSHOT_MODEL, device=-1, use_fast=False)

    new_rows, n_batches = [], 0
    try:
        for chunk in tqdm(list(batches(todo, batch_size)), desc="zero-shot", unit="batch"):
            texts = chunk["text"].tolist()
            if backend == "hf":
                outs = zs(
                    texts,
                    candidate_labels=list(LABEL_DESCRIPTIONS.values()),
                    hypothesis_template=HYPOTHESIS_TEMPLATE,
                    multi_label=True,
                    batch_size=batch_size,
                )
                if isinstance(outs, dict):
                    outs = [outs]
                scores = [{desc_to_key[l]: float(s) for l, s in zip(o["labels"], o["scores"])} for o in outs]
            else:
                scores = []
                for t in texts:
                    lab = keyword_label(t)
                    scores.append({k: (0.9 if k == lab else 0.1) for k in keys})
            for (_, row), sc in zip(chunk.iterrows(), scores):
                top = max(sc, key=sc.get)
                rec = {"order_id": row["order_id"], "text_hash": row["text_hash"],
                       "zs_top_label": top, "zs_top_score": sc[top]}
                rec.update({f"zs_{k}": sc[k] for k in keys})
                new_rows.append(rec)
            n_batches += 1
            if n_batches % CHECKPOINT_EVERY == 0:
                cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
                save_cache(cache, "zeroshot", backend)
                new_rows = []
    except KeyboardInterrupt:
        print("\n  interrupted - saving progress, re-run to resume")
        cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
        save_cache(cache, "zeroshot", backend)
        sys.exit(130)
    cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
    cache = cache.drop_duplicates(["order_id", "text_hash"], keep="last")
    save_cache(cache, "zeroshot", backend)
    return cache


def run_zeroshot_gemini(todo: pd.DataFrame, cache: pd.DataFrame, model: str, batch: int, rpm: float) -> pd.DataFrame:
    """Complaint tagging with the Gemini API: ~100 comments per request, cached after every request.

    Gemini picks one of the 4 complaint types or 'other' itself, so its rows get zs_top_score = 1.0
    (the --other-threshold is for zero-shot scores only); its own confidence is kept in gemini_confidence.
    """
    from src.ai.gemini_client import DailyQuotaExceeded, GeminiError, classify_batch, get_api_key

    if todo.empty:
        print("  zero-shot: everything already cached")
        return cache
    try:
        key = get_api_key()
    except GeminiError as e:
        raise SystemExit(str(e))
    keys = list(LABEL_DESCRIPTIONS)
    chunks = list(batches(todo, batch))
    print(f"  complaint tagging: {len(todo):,} comments via Gemini ({model}), {len(chunks)} requests "
          f"at <= {rpm:g}/min (about {len(chunks) / rpm:.0f} min)")
    min_gap = 60.0 / rpm
    last = 0.0
    try:
        for chunk in tqdm(chunks, desc="gemini", unit="req"):
            wait = min_gap - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            last = time.time()
            result = classify_batch(chunk["text"].tolist(), model, key)
            rows = []
            for i, (_, row) in enumerate(chunk.iterrows()):
                if i not in result:
                    continue  # missing from the answer: retried on the next run
                label, conf = result[i]
                rec = {"order_id": row["order_id"], "text_hash": row["text_hash"],
                       "zs_top_label": label, "zs_top_score": 1.0, "gemini_confidence": conf}
                rec.update({f"zs_{k}": (1.0 if k == label else 0.0) for k in keys})
                rows.append(rec)
            if rows:
                cache = pd.concat([cache, pd.DataFrame(rows)], ignore_index=True)
                save_cache(cache, "zeroshot", "gemini")
    except DailyQuotaExceeded:
        print("\n  Daily free quota reached. Progress is saved; re-run the same command after midnight "
              "Pacific time (3 am Eastern) to continue.")
        sys.exit(2)
    except GeminiError as e:
        raise SystemExit(f"\n  Gemini error: {e}\n  Progress is saved; fix the problem and re-run.")
    except KeyboardInterrupt:
        print("\n  interrupted - progress is saved, re-run to resume")
        sys.exit(130)
    missing = len(todo_rows(todo, cache))
    if missing:
        print(f"  {missing} comments were not returned by Gemini; re-run the same command to fill them in.")
    return cache.drop_duplicates(["order_id", "text_hash"], keep="last")


# ---------------------------------------------------------------- assemble + load
def assemble(reviews, sent_cache, zs_cache, backend, threshold, zeroshot_all) -> pd.DataFrame:
    out = reviews.merge(sent_cache, on=["order_id", "text_hash"], how="left")
    out["is_unhappy"] = (out["review_score"] <= 3) | (out["sentiment_label"] == "negative")
    if not zs_cache.empty:
        out = out.merge(zs_cache, on=["order_id", "text_hash"], how="left")
    else:
        out["zs_top_label"] = None
        out["zs_top_score"] = None

    def decide(r):
        if not r["is_unhappy"]:
            return "no_complaint"
        if pd.isna(r["zs_top_label"]):
            return None  # should not happen; means zero-shot was skipped
        return r["zs_top_label"] if r["zs_top_score"] >= threshold else "other"

    out["complaint_type"] = out.apply(decide, axis=1)
    out["keyword_label"] = out["text"].map(keyword_label)
    out["keyword_complaint_type"] = out["keyword_label"].where(out["is_unhappy"], "no_complaint")
    out["ai_backend"] = backend
    out["zeroshot_scope"] = "all" if zeroshot_all else "unhappy_only"
    out["processed_at"] = datetime.now().isoformat(timespec="seconds")
    return out.drop(columns=["comment_text"])


def load_into_duckdb(path) -> None:
    con = connect()
    con.execute("create schema if not exists ai")
    con.execute(f"create or replace table ai.review_ai as select * from read_parquet('{path.as_posix()}')")
    con.execute(
        """
        create or replace view ai.reviews_enriched as
        select
            r.*,
            a.sentiment_label, a.sentiment_score, a.sent_negative, a.sent_neutral, a.sent_positive,
            a.is_unhappy, a.complaint_type, a.zs_top_label, a.zs_top_score,
            a.keyword_label, a.keyword_complaint_type, a.ai_backend
        from marts.fct_reviews r
        left join ai.review_ai a using (order_id)
        """
    )
    n = con.execute("select count(*) from ai.review_ai").fetchone()[0]
    mix = con.execute(
        "select complaint_type, count(*) n from ai.review_ai group by 1 order by n desc"
    ).df()
    con.close()
    print(f"  loaded ai.review_ai ({n:,} rows) and view ai.reviews_enriched")
    print(mix.to_string(index=False))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int, default=None, help="Only process N random comments (e.g. 500 to test)")
    p.add_argument("--batch-size", type=int, default=16)
    p.add_argument("--backend", choices=["hf", "keyword"], default="hf",
                   help="hf = Hugging Face models (default); keyword = regex rules, no download")
    p.add_argument("--zeroshot-backend", choices=["hf", "keyword", "gemini"], default=None,
                   help="Complaint tagging backend (default: same as --backend). "
                        "gemini = free Gemini API, needs GEMINI_API_KEY; much faster than CPU zero-shot")
    p.add_argument("--gemini-model", default=None, help="Gemini model id (default: gemini-flash-lite-latest)")
    p.add_argument("--gemini-batch", type=int, default=100, help="Comments per Gemini request")
    p.add_argument("--gemini-rpm", type=float, default=10, help="Max Gemini requests per minute (free-tier safe)")
    p.add_argument("--zeroshot-all", action="store_true", help="Tag every comment, not only unhappy ones (slower)")
    p.add_argument("--other-threshold", type=float, default=0.5)
    p.add_argument("--threads", type=int, default=None, help="CPU threads for torch (default: all cores)")
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    con = connect(read_only=True)
    if not table_exists(con, "marts", "fct_reviews"):
        raise SystemExit("marts.fct_reviews not found. Run: python run_all.py --steps load,dbt")
    con.close()

    if args.backend == "hf":
        try:
            import torch
            import transformers  # noqa: F401
        except ImportError:
            raise SystemExit("transformers/torch not installed. pip install -r requirements.txt "
                             "(or use --backend keyword to test without models)")
        if args.threads:
            torch.set_num_threads(args.threads)
        print(f"  torch {torch.__version__}, CPU threads: {torch.get_num_threads()}")

    t0 = time.time()
    reviews = fetch_reviews(args.limit, args.seed)
    print(f"Comments selected: {len(reviews):,}" + (f" (limit {args.limit})" if args.limit else ""))

    sent_cache = load_cache("sentiment", args.backend)
    sent_cache = run_sentiment(todo_rows(reviews, sent_cache), sent_cache, args.backend, args.batch_size)

    tmp = reviews.merge(sent_cache, on=["order_id", "text_hash"], how="left")
    unhappy = (tmp["review_score"] <= 3) | (tmp["sentiment_label"] == "negative")
    zs_input = reviews if args.zeroshot_all else reviews[unhappy.values]
    zs_backend = args.zeroshot_backend or args.backend
    zs_cache = load_cache("zeroshot", zs_backend)
    if zs_backend == "gemini":
        from src.ai.gemini_client import DEFAULT_MODEL

        zs_cache = run_zeroshot_gemini(todo_rows(zs_input, zs_cache), zs_cache,
                                       args.gemini_model or DEFAULT_MODEL, args.gemini_batch, args.gemini_rpm)
    else:
        zs_cache = run_zeroshot(todo_rows(zs_input, zs_cache), zs_cache, zs_backend, args.batch_size)

    backend_label = args.backend if zs_backend == args.backend else f"{args.backend}+{zs_backend}"
    out = assemble(reviews, sent_cache, zs_cache, backend_label, args.other_threshold, args.zeroshot_all)
    AI_DIR.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUTPUT, index=False)
    print(f"  wrote {OUTPUT} ({len(out):,} rows) in {time.time() - t0:,.0f}s")
    load_into_duckdb(OUTPUT)


if __name__ == "__main__":
    main()
