"""Tiny Gemini API client (standard library only) for batch complaint tagging.

Sends ~100 comments per request and asks for structured JSON back, so ~16k unhappy
comments need only ~160 requests: small enough for the free tier.

Setup:
  1. Create a free API key at https://aistudio.google.com/apikey
  2. PowerShell (this window only):  $env:GEMINI_API_KEY = "your-key"
     Mac/Linux:                      export GEMINI_API_KEY="your-key"
  Never write the key into a file in this project or commit it.

Note: on the free tier Google may use prompts to improve its products. The Olist
reviews are a public dataset, so that's fine here; don't send private data this way.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
DEFAULT_MODEL = "gemini-flash-lite-latest"

LABELS = ["late_delivery", "damaged_wrong_item", "missing_item", "seller_communication", "other"]

INSTRUCTIONS = """You label complaints in customer reviews from a Brazilian e-commerce marketplace.
The reviews are in Portuguese and come from unhappy customers.
For EACH review, choose exactly one label:
- late_delivery: the order is late, slow, past the promised date, or has not arrived yet ("não recebi", "atrasado", "prazo")
- damaged_wrong_item: broken, defective, does not work, wrong product/colour/size, counterfeit
- missing_item: some items missing, incomplete order, only part of the order arrived
- seller_communication: seller or customer service does not answer, bad service, no response to contact
- other: unhappy for another reason (quality, price, didn't like it) or no clear complaint
If a review mentions several problems, choose the main one (the one the customer is most upset about).
Return one object per review with the same id, the label, and your confidence from 0 to 1."""

RESPONSE_SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "INTEGER"},
            "label": {"type": "STRING", "enum": LABELS},
            "confidence": {"type": "NUMBER"},
        },
        "required": ["id", "label", "confidence"],
    },
}


class DailyQuotaExceeded(Exception):
    pass


class GeminiError(Exception):
    pass


def get_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise GeminiError(
            "GEMINI_API_KEY is not set. Create a free key at https://aistudio.google.com/apikey, then\n"
            '  PowerShell:  $env:GEMINI_API_KEY = "your-key"\n'
            '  Mac:         export GEMINI_API_KEY="your-key"'
        )
    return key


def _request(url: str, key: str, body: dict | None = None, timeout: int = 120) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url, data=data, method="POST" if body is not None else "GET",
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def list_models(key: str) -> list[str]:
    try:
        data = _request(f"{BASE_URL}/models?pageSize=200", key)
        return [m["name"].replace("models/", "") for m in data.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    except Exception:
        return []


def _retry_delay(err_body: str) -> float | None:
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', err_body)
    return float(m.group(1)) if m else None


def classify_batch(texts: list[str], model: str, key: str, max_retries: int = 6) -> dict[int, tuple[str, float]]:
    """Return {index_in_batch: (label, confidence)}. Missing ids are simply left out."""
    payload = json.dumps([{"id": i, "text": t} for i, t in enumerate(texts)], ensure_ascii=False)
    body = {
        "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": [{"role": "user", "parts": [{"text": payload}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    url = f"{BASE_URL}/models/{model}:generateContent"
    delay = 10.0
    for attempt in range(1, max_retries + 1):
        try:
            data = _request(url, key, body)
            break
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            if e.code == 429:
                if "PerDay" in err or "per day" in err.lower():
                    raise DailyQuotaExceeded(err[:300])
                wait = _retry_delay(err) or delay
                print(f"\n    rate limited (429), waiting {wait:.0f}s (attempt {attempt}/{max_retries})")
                time.sleep(wait + 1)
                delay = min(delay * 2, 120)
                continue
            if e.code == 404:
                available = [m for m in list_models(key) if "flash" in m]
                raise GeminiError(f"Model '{model}' not found. Pick one with --gemini-model. "
                                  f"Models your key can use: {available or '(could not list)'}")
            if e.code in (400, 401, 403):
                raise GeminiError(f"HTTP {e.code}: {err[:400]}")
            print(f"\n    server error {e.code}, retrying in {delay:.0f}s")
            time.sleep(delay)
            delay = min(delay * 2, 120)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            print(f"\n    network error ({e}), retrying in {delay:.0f}s")
            time.sleep(delay)
            delay = min(delay * 2, 120)
    else:
        raise GeminiError("Gave up after repeated errors; re-run later (progress is cached).")

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        items = json.loads(text)
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        print(f"\n    could not parse a response ({e}); this batch will be retried on the next run")
        return {}
    out = {}
    for it in items:
        try:
            i = int(it["id"])
            label = it["label"] if it["label"] in LABELS else "other"
            conf = float(it.get("confidence", 0.0))
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= i < len(texts):
            out[i] = (label, max(0.0, min(1.0, conf)))
    return out
