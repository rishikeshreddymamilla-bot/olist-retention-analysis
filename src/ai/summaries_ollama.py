"""Step 4b (optional) - Summarize the top complaint themes per category with a local Ollama model.

About 20 calls in total (one per category), so it takes a few minutes on CPU.
If Ollama is not installed or not running, this step prints a message and exits
cleanly (exit code 0) so run_all.py keeps going.

Setup (once):  install Ollama from https://ollama.com, then `ollama pull llama3.2:3b`

Usage:
    python -m src.ai.summaries_ollama
    python -m src.ai.summaries_ollama --model llama3.2:3b --categories 20 --per-category 40
"""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.error
import urllib.request

import pandas as pd

from src.common import AI_DIR, RESULTS_DIR, connect, table_exists, write_json

OLLAMA_URL = "http://localhost:11434"
CACHE = AI_DIR / "category_summaries.parquet"

PROMPT = """You are analysing customer complaints from a Brazilian e-commerce marketplace.
Below are {n} negative reviews (in Portuguese) for products in the category "{category}".

{reviews}

In English, list the 3 most common complaint themes as short bullet points (max 15 words each),
most frequent first. Then give one sentence with the single most useful fix for the business.
Do not invent details that are not in the reviews."""


def ollama_available() -> list[str] | None:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=3) as r:
            data = json.load(r)
        return [m["name"] for m in data.get("models", [])]
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        return None


def _post(body: dict) -> dict:
    req = urllib.request.Request(f"{OLLAMA_URL}/api/generate", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)


def generate(model: str, prompt: str) -> str:
    """Ask Ollama for a summary. Thinking models (Gemma 4, Qwen 3, DeepSeek-R1...) can spend the
    whole token budget "thinking" and return an empty answer, so thinking is switched off and the
    budget is generous. Models that don't support the think option are retried without it."""
    body = {"model": model, "prompt": prompt, "stream": False, "think": False,
            "options": {"temperature": 0.2, "num_predict": 800}}
    try:
        data = _post(body)
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        body.pop("think")
        data = _post(body)
    return (data.get("response") or "").strip()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="llama3.2:3b")
    p.add_argument("--categories", type=int, default=20)
    p.add_argument("--per-category", type=int, default=40)
    args = p.parse_args()

    models = ollama_available()
    if models is None:
        print("SKIP: Ollama is not running at http://localhost:11434 (optional step).\n"
              "      Install from https://ollama.com and run `ollama pull llama3.2:3b` to enable it.")
        return
    if not any(m == args.model or m.startswith(args.model + ":") or m.split(":")[0] == args.model.split(":")[0]
               for m in models):
        print(f"SKIP: model '{args.model}' not pulled. Run: ollama pull {args.model}  (available: {models})")
        return

    con = connect(read_only=True)
    if not table_exists(con, "ai", "review_ai"):
        print("SKIP: ai.review_ai not found. Run the AI step first (python -m src.ai.review_ai).")
        return
    df = con.execute(
        """
        select r.main_category as category, a.text
        from ai.review_ai a
        join marts.fct_reviews r using (order_id)
        where a.is_unhappy and r.review_score <= 2
        """
    ).df()
    con.close()

    top = df["category"].value_counts().head(args.categories).index.tolist()
    cache = pd.read_parquet(CACHE) if CACHE.exists() else pd.DataFrame(columns=["key", "category", "summary"])
    done = set(cache["key"])
    rows = []
    for i, cat in enumerate(top, 1):
        sample = df[df["category"] == cat].sample(n=min(args.per_category, (df["category"] == cat).sum()),
                                                   random_state=42)
        reviews = "\n".join(f"- {t}" for t in sample["text"])
        prompt = PROMPT.format(n=len(sample), category=cat, reviews=reviews)
        key = hashlib.md5((args.model + prompt).encode()).hexdigest()
        if key in done:
            print(f"  [{i}/{len(top)}] {cat}: cached")
            continue
        print(f"  [{i}/{len(top)}] {cat}: asking {args.model} ...", flush=True)
        try:
            summary = generate(args.model, prompt)
        except Exception as e:  # keep going if one call fails
            print(f"     failed: {e}")
            continue
        if not summary:
            print("     empty answer (not cached); try another model with --model")
            continue
        rows.append({"key": key, "category": cat, "n_reviews": len(sample), "model": args.model, "summary": summary})
        cache = pd.concat([cache, pd.DataFrame(rows[-1:])], ignore_index=True)
        cache.to_parquet(CACHE, index=False)

    cache = cache[cache["summary"].fillna("").str.strip() != ""]  # drop empty answers from older runs
    cache.to_parquet(CACHE, index=False)
    latest = cache[cache["category"].isin(top)].drop_duplicates("category", keep="last")
    themes = {r["category"]: r["summary"] for _, r in latest.iterrows()}
    write_json(RESULTS_DIR / "ai_themes.json", {"model": args.model, "themes": themes})


if __name__ == "__main__":
    main()
