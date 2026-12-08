# Slides outline (5 slides)
_Generated 2026-12-08 from results/*.json_

## Slide 1 - The problem
- Question: why do unhappy customers not come back, and what should we fix first?
- 98,199 orders, R$15,735,527 revenue, 2016-09 to 2018-09
- Only 3.04% of customers ever buy twice; 14.7% of reviews are 1-2★
- Visual: monthly revenue line (results/sql/01_monthly_revenue.csv)

## Slide 2 - What unhappy customers complain about
- late delivery: 3,786 first-time customers
- damaged/wrong item: 2,621 first-time customers
- other complaint: 2,543 first-time customers
- missing item: 1,566 first-time customers
- seller communication: 706 first-time customers
- Visual: complaint-type bar chart (dashboard, Complaints page)

## Slide 3 - Complaints vs coming back
- damaged/wrong item: 1.49% come back (-0.72 pp vs no-complaint, 95% CI -1.18 pp to -0.14 pp; n=2,621; CI excludes 0)
- other complaint: 1.49% come back (-0.71 pp vs no-complaint, 95% CI -1.18 pp to -0.12 pp; n=2,543; CI excludes 0)
- late delivery: 1.51% come back (-0.70 pp vs no-complaint, 95% CI -1.11 pp to -0.21 pp; n=3,786; CI excludes 0)
- Late first orders: 1.52% return vs 1.93% on time (Cohen's h -0.03, negligible)
- Caveat on slide: correlation, not causation

## Slide 4 - Fix first
- States: RJ (20.7% bad reviews, late 11.9%, +761 excess); BA (18.9% bad reviews, late 11.9%, +140 excess); CE (19.7% bad reviews, late 13.7%, +66 excess)
- Categories: bed_bath_table (16.6% bad reviews, late 7.3%, +173 excess); office_furniture (22.6% bad reviews, late 8.0%, +100 excess); furniture_decor (16.2% bad reviews, late 7.1%, +96 excess)
- Sellers: seller 7c67e144… (25.7% bad reviews, late 9.0%, +108 excess); seller 2eb70248… (50.2% bad reviews, late 10.9%, +70 excess); seller 4a3ca931… (18.4% bad reviews, late 9.9%, +65 excess)
- Visual: late rate by state bar chart

## Slide 5 - Recommendations and confidence
- Honest delivery estimates in worst states; seller late-rate SLA; late-order recovery A/B test
- Model check: predicts 1-2★ on unseen months with AUC 0.63 (lateness alone 0.61)
- AI label accuracy 75% on 200 hand-labelled reviews
