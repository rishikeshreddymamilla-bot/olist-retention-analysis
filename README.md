# Why do customers leave bad reviews and not come back?

An end-to-end retention and complaint analysis of the **Olist Brazilian E-Commerce** dataset
(~100k orders, 2016–2018, review comments in Portuguese). It's built as a local data stack:
DuckDB warehouse, dbt models with tests, SQL analyses, AI review tagging (a local Hugging Face
model plus Gemini's free tier), statistics, a predictive model, a Streamlit dashboard, and an
auto-generated memo.

**Total cost: $0.** Free, open-source tools and free tiers only. No paid APIs, no cloud warehouse, no GPU.

## Business question
What do unhappy customers complain about, how much does each complaint type (late delivery,
damaged/wrong item, missing item, seller communication, other) lower the chance they buy
again, and which states, sellers and categories should be fixed first?

## Architecture

```
 data/raw/*.csv  (9 Kaggle files)
        │  src/load/load_raw.py
        ▼
 DuckDB  data/olist.duckdb
   raw.*            all-text copies of the CSVs
        │  dbt (dbt_olist/)  run + test
        ▼
   staging.stg_*    typed, English snake_case, de-duplicated
   marts.fct_orders / fct_reviews / dim_customers / dim_sellers / dim_products
        │                                   │
        │ sql/*.sql (src/analysis)          │ AI layer (src/ai)
        ▼                                   ▼
   results/sql/*.csv                 data/ai/review_ai.parquet ──► ai.review_ai
   results/sql_summary.json             sentiment: XLM-R, local CPU (all 42k comments)
                                        complaint type: Gemini free tier (unhappy comments)
                                        theme summaries: Gemma 4 via Ollama (optional)
        │                                   │
        └──────────────┬────────────────────┘
                       ▼
        src/validation  (200 hand labels → accuracy, confusion matrix)
        src/stats       (chi-square, late vs on-time CI, effect size)
        src/model       (logistic regression, time split, AUC, calibration)
                       │
                       ▼
        results/*.json ──► src/report ──► reports/memo.md, reports/slides_outline.md
                       │
                       ▼
        Streamlit dashboard (dashboard/app.py, reads DuckDB read-only)
```

## Project layout

| Path | What it is |
|---|---|
| `run_all.py` | Runs every step in order (`--steps`, `--from`, `--skip`, `--limit`, `--sample`) |
| `src/load/` | CSV → DuckDB `raw` schema |
| `dbt_olist/` | dbt project: staging + marts, generic and custom tests |
| `sql/` | 8 commented analyses (window functions, `QUALIFY`, `GROUPING SETS`) |
| `src/ai/` | Local sentiment, complaint tagging (Gemini, local zero-shot or keywords), caching, optional Ollama summaries |
| `src/validation/` | Export 200 reviews to label; evaluate AI vs your labels |
| `src/stats/` | Chi-square, two-proportion CI (Newcombe), Cohen's h |
| `src/model/` | Logistic regression for 1–2★ reviews |
| `src/report/` | Writes memo, slide outline and the findings below from `results/*.json` |
| `dashboard/` | 3-page Streamlit app |
| `tools/make_sample_data.py` | Synthetic data with the real schema, for a 1-minute smoke test |
| `snowflake_optional/` | **Optional**, not used by the main pipeline: Snowflake + Cortex AI version |

## How to run (short version)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Mac: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu   # small CPU-only build
pip install -r requirements.txt

# smoke test, no downloads, ~1 minute, FAKE data:
python run_all.py --sample --ai-backend keyword

# real data: put the 9 Kaggle CSVs in data/raw/, then
# free Gemini key from https://aistudio.google.com/apikey (never commit it)
#   Windows PowerShell:  $env:GEMINI_API_KEY = "your-key"
#   Mac:                 export GEMINI_API_KEY="your-key"
python run_all.py --limit 500 --zeroshot-backend gemini   # test on 500 comments first
python run_all.py --zeroshot-backend gemini               # full run (cached; resumes after errors)
python -m src.ai.summaries_ollama --model gemma4:e2b      # optional theme summaries (needs Ollama)
streamlit run dashboard/app.py
```

**Why two AI backends (measured on a 4-thread laptop CPU, ~42k comments).** Local sentiment (XLM-R)
took about 52 minutes for all comments. Local zero-shot complaint tagging (mDeBERTa) was measured at
about 38 hours, because it runs one model pass per complaint type. So complaint tagging moved to
Gemini's free tier: ~16k unhappy comments in ~160 requests of 100, with structured JSON output.
Every result is cached to Parquet, so re-runs take seconds and a stopped run (Ctrl+C, a 503 from
Google, or the daily free quota) resumes where it left off. `--zeroshot-backend hf` keeps everything
local if you have the time or a faster machine.

### Validating the AI (step 5)
1. `python run_all.py --steps labels` writes `data/labels/to_label.csv` (200 reviews: half unhappy,
   half not; the AI's answers are left out so they can't bias the labels).
2. Open it in Google Sheets, add `=GOOGLETRANSLATE(C2,"pt","en")` in a new column, and fill `my_label`
   with one of: `late_delivery`, `damaged_wrong_item`, `missing_item`, `seller_communication`, `other`,
   `no_complaint`. When a review has several problems, label the main one. Download as CSV.
3. `python run_all.py --steps evaluate,report` prints accuracy, precision/recall, failure patterns,
   sentiment-vs-stars agreement, and saves `results/confusion_matrix.png`.

## Key definitions
- **Late:** delivered after the estimated delivery date (compared as dates). `days_late` = delivered − estimated.
- **Customer:** `customer_unique_id` (Olist's `customer_id` changes with every order).
- **Repurchase (retention outcome):** the same person places another valid order 2–180 days later.
  Only measured for orders with a full 180-day window, so recent orders aren't counted as churn.
- **Complaint type:** only for unhappy comments (≤3★ or negative sentiment). Gemini picks one of the
  4 types or `other` (the main problem if there are several). Happy comments = `no_complaint`.
- **Fix-first priority:** excess 1–2★ reviews = reviews × (entity bad-review rate − marketplace rate).

## Findings
_Filled in automatically by `python run_all.py --steps report` from `results/*.json`._

<!-- FINDINGS:START -->
- 6.8% of delivered orders arrive late; late orders average 2.27★ vs 4.29★ on time.
- First-time customers with a late order come back within 180 days at 1.52% vs 1.93% (-0.40 pp, 95% CI -0.72 pp to -0.02 pp).
- damaged/wrong item: 1.49% come back (-0.72 pp vs no-complaint, 95% CI -1.18 pp to -0.14 pp; n=2,621; CI excludes 0)
- other complaint: 1.49% come back (-0.71 pp vs no-complaint, 95% CI -1.18 pp to -0.12 pp; n=2,543; CI excludes 0)
- late delivery: 1.51% come back (-0.70 pp vs no-complaint, 95% CI -1.11 pp to -0.21 pp; n=3,786; CI excludes 0)
- Never-fulfilled orders (mostly 'unavailable'/'canceled') get 79.5% 1-2★ reviews (avg 1.72★), about 490 excess bad reviews.
- Fix first - states: RJ (20.7% bad reviews, late 11.9%, +761 excess); BA (18.9% bad reviews, late 11.9%, +140 excess); CE (19.7% bad reviews, late 13.7%, +66 excess).
- Fix first - categories: bed_bath_table (16.6% bad reviews, late 7.3%, +173 excess); office_furniture (22.6% bad reviews, late 8.0%, +100 excess); furniture_decor (16.2% bad reviews, late 7.1%, +96 excess).
- 1-2★ review model: test AUC 0.63 on months after 2018-05.
- AI complaint labels: 75% accuracy on 200 hand-labelled reviews.
<!-- FINDINGS:END -->

Full write-up: [`reports/memo.md`](reports/memo.md) · slide outline: [`reports/slides_outline.md`](reports/slides_outline.md)

## Dashboard (Streamlit)
![Streamlit dashboard: executive overview](docs/overview.png)
![Streamlit dashboard: delivery and retention](docs/delivery.png)

## Power BI report
The same data as a 4-page Power BI report (star schema, 17 DAX measures, seller drill-through).
Late orders average 2.27★ vs 4.29★ on time, and the report's numbers match the SQL results exactly.
Details: [`powerbi/README.md`](powerbi/README.md) · PDF: [`powerbi/olist_report.pdf`](powerbi/olist_report.pdf)

![Power BI overview](docs/powerbi_overview.png)

## Limitations
- **Correlation, not causation.** Late delivery, remote states and rarely re-bought categories go
  together. The stats show differences in repurchase, not what causes them. A voucher A/B test for
  customers with late orders would measure the causal effect.
- **Repurchase is rare in Olist** (a few % of customers), so groups like `missing_item` have wide CIs.
- **AI complaint labels are imperfect.** On 200 hand labels they reached 75% accuracy vs 66.5% for a
  keyword baseline (one labeller, working from Google Translate English, not a large gold set). Most
  disagreements are definitional: "never received" can be late or lost, delivery-company complaints have
  no category of their own, and low-star reviews with no real complaint had no "no complaint" option in
  the Gemini prompt. A next version would add "lost/never delivered" and "carrier problem" categories,
  allow "no complaint", and allow more than one label per review, then validate on a fresh labelled set.
- **Comments are optional.** Only ~40% of reviews have text, and people who write may differ from those who don't.
- **Distance** is approximated from zip-prefix centroids; the main seller/category is the most expensive item.
- **The payment reconciliation test** uses tolerances (installment interest and vouchers create small gaps);
  thresholds are in `dbt_olist/dbt_project.yml`.

## Tech
DuckDB · dbt-core + dbt-duckdb · pandas · SciPy · scikit-learn · Hugging Face transformers (CPU) ·
Gemini API (free tier) · Streamlit · Power BI (DAX, star schema) · Plotly · Matplotlib
