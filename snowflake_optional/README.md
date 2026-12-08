# OPTIONAL: Snowflake + Cortex AI version

> **The main project never uses this folder.** Everything in the main pipeline is local and free.
> Skip this folder unless you want "Snowflake" on your resume and have a free trial.

## WARNING: read before running anything
- **Test on 500 rows first.** Cortex AI functions are billed per token. Every query in
  `02_cortex_ai.sql` uses `LIMIT 500` on purpose. Only remove it after you have checked
  the credit usage of the 500-row run in *Admin -> Cost Management*.
- **Use an X-Small warehouse with auto-suspend** (60 seconds). `01_setup_and_load.sql` creates one.
- **Stay inside the free trial credits.** Don't add a credit card, and set the resource
  monitor in `01_setup_and_load.sql` so the warehouse suspends before credits run out.
- Cortex AI functions are not available in every region or trial account. If a function
  is missing, your account/region doesn't support it. Don't upgrade to make it work.
- AI_TRANSLATE / AI_SENTIMENT / AI_CLASSIFY on all ~40k comments costs real credits.
  The local Hugging Face pipeline in the main project does the same job for $0.

## Steps
1. Create a free trial at snowflake.com (pick an AWS US region; most Cortex features are there).
2. In a Snowsight worksheet, run `01_setup_and_load.sql` section by section.
   Upload the 9 CSVs into the stage with Snowsight (*Data -> Add Data -> Load files into a stage*),
   or with SnowSQL: `PUT file://data/raw/*.csv @olist_stage AUTO_COMPRESS=TRUE;`
3. Run `02_cortex_ai.sql` (500 rows).
4. Compare the Cortex labels with your local labels: export `CORTEX_REVIEW_AI` as CSV and join on order_id.
