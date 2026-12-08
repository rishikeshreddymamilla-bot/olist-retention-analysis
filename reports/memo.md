# Memo: Why unhappy Olist customers don't come back - and what to fix first
_Generated 2026-12-08 from results/*.json by src/report/build_report.py_

## Question
What do unhappy customers complain about, how much does each complaint type lower the chance they buy again, and which states, sellers and categories should be fixed first?

## Answer in brief
- **Late delivery mainly hurts ratings; its link to repurchase is real but very small (Cohen's h -0.03, negligible).** 6.8% of delivered orders arrive late. Late orders average 2.27★ vs 4.29★ on time, and late first-time customers come back within 180 days at 1.52% vs 1.93% (-0.40 pp, 95% CI -0.72 pp to -0.02 pp).
- **Most common complaint among first-time customers:** late delivery (3,786 customers).
- Repurchase differs between complaint groups and happy customers (chi-square p=0.009, Cramér's V=0.023, a very small effect). The base 180-day repurchase rate is only 1.89%, so retention is low for everyone, complaint or not.
- Complaint types do not differ from each other in repurchase (p=0.586), so which complaint matters less than whether there was one.
- **Orders that were never fulfilled are the worst experience:** 79.5% of them get 1-2★ (avg 1.72★) vs 14.7% overall, about 490 excess bad reviews from 756 reviewed orders.

## Evidence
- Scope: 98,199 valid orders, R$15,735,527 revenue, AOV R$160, 2016-09 to 2018-09; 94,990 customers, repeat rate 3.04%.
- 1-2★ reviews: 62.4% of late orders vs 9.3% of on-time orders.
- Repeat rate by complaint type (first orders, 180 days):
  - damaged/wrong item: 1.49% come back (-0.72 pp vs no-complaint, 95% CI -1.18 pp to -0.14 pp; n=2,621; CI excludes 0)
  - other complaint: 1.49% come back (-0.71 pp vs no-complaint, 95% CI -1.18 pp to -0.12 pp; n=2,543; CI excludes 0)
  - late delivery: 1.51% come back (-0.70 pp vs no-complaint, 95% CI -1.11 pp to -0.21 pp; n=3,786; CI excludes 0)
  - missing item: 1.92% come back (-0.29 pp vs no-complaint, 95% CI -0.90 pp to +0.54 pp; n=1,566; CI includes 0, not conclusive)
  - seller communication: 2.12% come back (-0.08 pp vs no-complaint, 95% CI -0.94 pp to +1.29 pp; n=706; CI includes 0, not conclusive)
- A logistic regression predicts 1-2★ reviews on later, unseen months with AUC 0.63 (lateness alone: 0.61), so delivery lateness carries most of the signal.
- AI labels checked against 200 hand-labelled reviews: accuracy 75% (keyword baseline 66%); sentiment agrees with stars on 77% of reviews (94% when the model isn't neutral).

## Fix first (ranked by excess 1-2★ reviews vs marketplace average)
- **States:** RJ (20.7% bad reviews, late 11.9%, +761 excess); BA (18.9% bad reviews, late 11.9%, +140 excess); CE (19.7% bad reviews, late 13.7%, +66 excess)
- **Categories:** bed_bath_table (16.6% bad reviews, late 7.3%, +173 excess); office_furniture (22.6% bad reviews, late 8.0%, +100 excess); furniture_decor (16.2% bad reviews, late 7.1%, +96 excess)
- **Sellers:** seller 7c67e144… (25.7% bad reviews, late 9.0%, +108 excess); seller 2eb70248… (50.2% bad reviews, late 10.9%, +70 excess); seller 4a3ca931… (18.4% bad reviews, late 9.9%, +65 excess)

## Recommendations
1. **Make delivery promises honest in the worst states.** Pad estimated delivery dates where late rates are highest. A later date that is met beats an early date that is missed.
2. **Seller SLA program.** Put the top excess-negative sellers on a late-rate target with a warning, then reduced visibility if they don't improve.
3. **Recovery flow for late orders.** Proactive message + small voucher when an order passes its estimated date. Run it as an A/B test to measure the causal effect on repurchase (this analysis can't).
4. **Packaging/QA checks** for the categories with most damaged/wrong-item complaints.
5. **Stop selling what isn't in stock.** Most orders with no items are 'unavailable' or 'canceled': sync seller inventory and block listings that can't be fulfilled.

## Caveats
- Observational data: the differences are associations, not proof of cause (remote states, rarely re-bought categories and who writes comments are all confounders).
- Repurchase is rare overall, so some complaint groups have wide confidence intervals.
- Complaint types come from an LLM (Gemini free tier) prompted with category definitions, not a classifier trained on labelled data; see the validation numbers above. "Never received" reviews can be read as late or lost, which is the main source of disagreement with the hand labels.

## Dashboard
![Executive overview](docs/overview.png)
![Delivery & retention](docs/delivery.png)