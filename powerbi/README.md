# Power BI report: Olist complaints, delivery and retention

A 4-page Power BI report on the same Olist data as the rest of this project (about 100K orders,
2016–2018), built on a star schema with DAX measures and a seller drill-through.
Every number below matches the SQL results in [`reports/memo.md`](../reports/memo.md).

- **Report file:** [`olist_retention.pbix`](olist_retention.pbix) (open in Power BI Desktop, free on Windows)
- **PDF version:** [`olist_report.pdf`](olist_report.pdf) (no Power BI needed)
- **Formulas:** [`measures.dax`](measures.dax)

![Overview page](../docs/powerbi_overview.png)

## What each page shows

| Page | Question it answers | Key numbers |
|---|---|---|
| **Overview** | How big is the business, and how healthy? | R$15.74M revenue · 98K orders · AOV R$160 · 4.09★ average · 6.77% of orders late · only 1.89% of first-time customers return within 180 days |
| **Delivery** | What does a late order cost? | Late orders average **2.27★ vs 4.29★** on time, but repurchase barely moves (**1.52% vs 1.93%**). Late rates are highest in the Northeast (AL, MA, SE) |
| **Complaints** | What do unhappy customers complain about, and who should be fixed first? | Late delivery is the most common complaint. Top seller to fix: 975 reviews, 25.7% bad (vs 14.7% marketplace), +108 excess bad reviews. Never-fulfilled orders get 79.5% bad reviews (+490 excess) |
| **Seller detail** (drill-through) | What's going wrong for one seller? | Right-click a seller on Complaints → Drill through. For the #1 seller the main complaint is damaged/wrong items, not late delivery |

![Complaints page](../docs/powerbi_complaints.png)

## Data model

A star schema: one fact table (one row per order) and four dimension tables, all many-to-one, single direction.

```
              dim_date (date table)
                     │
dim_customer ── fact_orders ── dim_seller
                     │
               dim_category
```

The tables are exported from the dbt marts in DuckDB by [`tools/export_powerbi.py`](../tools/export_powerbi.py).
Flags are stored as 1/0, so a rate is just an average (for example `Late Rate = AVERAGE(fact_orders[is_late])`).

## DAX highlights

17 measures in [`measures.dax`](measures.dax). The interesting ones:

- **Excess Bad Reviews**: `[Reviews] * ([Bad Review Rate] - [Marketplace Bad Review Rate])`, where the marketplace
  rate uses `REMOVEFILTERS()` so every seller is compared with the overall average. This is the same priority metric
  as the SQL analysis, made clickable.
- **Repurchase Rate 180d**: `CALCULATE(AVERAGE(...), is_first_order = 1)`, counting first orders only.
- **Revenue MoM %**: time intelligence with `DATEADD` on a marked date table.

## A bug worth knowing about: in DAX, blank equals 0

My first "on time" measure used `fact_orders[is_late] = 0` and showed **4.21★**, while the SQL said **4.29★**.
In DAX, `BLANK() = 0` is true, so the filter also pulled in about 2,900 never-delivered orders (is_late is blank for
them, and they average about 1.7★). Adding `NOT ISBLANK(fact_orders[is_late])` fixed it, and Power BI now matches
SQL exactly. Cross-checking the numbers between tools is what caught it.

## Limitations

- Observational data: late delivery goes with fewer return customers, but this report doesn't show that it causes it.
- Complaint types come from an LLM (Gemini) with 75% agreement against 200 hand labels; see the main README.
- The colour scale on the category × complaint matrix uses raw counts, so big categories look darker partly because
  they're big. Colouring by share within each category would be a next step.
