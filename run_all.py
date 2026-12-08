"""Run the whole pipeline in order, or just the steps you pick.

Steps (in order):
    load       CSVs in data/raw/ -> DuckDB raw schema
    dbt        dbt run (staging + marts) then dbt test
    sql        SQL analyses in sql/ -> results/sql/*.csv + results/sql_summary.json
    ai         local sentiment + zero-shot complaint tagging -> data/ai/review_ai.parquet + ai.review_ai
    summaries  optional Ollama theme summaries (skipped cleanly if Ollama isn't running)
    labels     export 200 reviews to data/labels/to_label.csv for hand labelling (never overwrites your labels)
    evaluate   score the AI against your hand labels (skipped until you fill my_label)
    stats      chi-square + late vs on-time repurchase difference -> results/stats.json
    model      logistic regression for 1-2 star reviews -> results/metrics.json
    report     reports/memo.md, reports/slides_outline.md, README findings

Examples:
    python run_all.py                              # everything
    python run_all.py --limit 500                  # everything, AI on 500 comments only (quick test)
    python run_all.py --steps load,dbt,sql         # only these steps
    python run_all.py --from stats                 # stats, model, report
    python run_all.py --skip ai,summaries          # everything except the AI steps
    python run_all.py --sample                     # use synthetic data from tools/make_sample_data.py
    python run_all.py --sample --ai-backend keyword  # full test in ~1 minute, no model downloads
    python run_all.py --from ai --zeroshot-backend gemini  # local sentiment, Gemini complaint tags
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = ["load", "dbt", "sql", "ai", "summaries", "labels", "evaluate", "stats", "model", "report"]
OPTIONAL = {"summaries", "labels", "evaluate"}  # a failure here never stops the run


def run(cmd: list[str], cwd: Path = ROOT, env: dict | None = None) -> int:
    print(f"\n$ {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd, cwd=str(cwd), env=env)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--steps", help=f"Comma-separated subset of: {','.join(STEPS)}")
    p.add_argument("--from", dest="from_step", choices=STEPS, help="Start at this step and run the rest")
    p.add_argument("--skip", default="", help="Comma-separated steps to skip")
    p.add_argument("--limit", type=int, help="AI step: only process N random comments")
    p.add_argument("--ai-backend", choices=["hf", "keyword"], default="hf")
    p.add_argument("--batch-size", type=int, default=16, help="AI step batch size")
    p.add_argument("--zeroshot-backend", choices=["hf", "keyword", "gemini"],
                   help="Complaint tagging backend (default: same as --ai-backend). gemini needs GEMINI_API_KEY")
    p.add_argument("--gemini-model", help="Gemini model id (default: gemini-flash-lite-latest)")
    p.add_argument("--sample", action="store_true", help="Load data/sample_raw (synthetic) instead of data/raw")
    p.add_argument("--strict", action="store_true", help="Stop if any dbt test fails")
    args = p.parse_args()

    if args.steps:
        steps = [s.strip() for s in args.steps.split(",") if s.strip()]
        bad = [s for s in steps if s not in STEPS]
        if bad:
            sys.exit(f"Unknown step(s): {bad}. Choose from {STEPS}")
        steps = [s for s in STEPS if s in steps]  # keep pipeline order
    elif args.from_step:
        steps = STEPS[STEPS.index(args.from_step):]
    else:
        steps = list(STEPS)
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    steps = [s for s in steps if s not in skip]

    db_path = (ROOT / "data" / "olist.duckdb").resolve()
    env = dict(os.environ, OLIST_DUCKDB_PATH=str(db_path), PYTHONUTF8="1")
    py = sys.executable
    dbt_dir = ROOT / "dbt_olist"

    print(f"Steps: {', '.join(steps)}")
    timings, warnings = {}, []
    for step in steps:
        t0 = time.time()
        print(f"\n{'=' * 70}\nSTEP: {step}\n{'=' * 70}", flush=True)
        if step == "load":
            if args.sample and not (ROOT / "data" / "sample_raw" / "olist_orders_dataset.csv").exists():
                rc = run([py, "tools/make_sample_data.py"], env=env)
                if rc:
                    sys.exit(rc)
            cmd = [py, "-m", "src.load.load_raw"] + (["--raw-dir", "data/sample_raw"] if args.sample else [])
            rc = run(cmd, env=env)
        elif step == "dbt":
            dbt = [py, "-m", "dbt.cli.main"]
            rc = run(dbt + ["run", "--profiles-dir", str(dbt_dir), "--project-dir", str(dbt_dir)], cwd=dbt_dir, env=env)
            if rc == 0:
                trc = run(dbt + ["test", "--profiles-dir", str(dbt_dir), "--project-dir", str(dbt_dir)],
                          cwd=dbt_dir, env=env)
                if trc:
                    msg = "dbt test reported failures (see output above)."
                    if args.strict:
                        sys.exit(msg + " Stopping because of --strict.")
                    warnings.append(msg + " Continuing; use --strict to stop on test failures.")
        elif step == "sql":
            rc = run([py, "-m", "src.analysis.run_sql"], env=env)
        elif step == "ai":
            cmd = [py, "-m", "src.ai.review_ai", "--backend", args.ai_backend, "--batch-size", str(args.batch_size)]
            if args.limit:
                cmd += ["--limit", str(args.limit)]
            if args.zeroshot_backend:
                cmd += ["--zeroshot-backend", args.zeroshot_backend]
            if args.gemini_model:
                cmd += ["--gemini-model", args.gemini_model]
            rc = run(cmd, env=env)
        elif step == "summaries":
            rc = run([py, "-m", "src.ai.summaries_ollama"], env=env)
        elif step == "labels":
            rc = run([py, "-m", "src.validation.export_labels"], env=env)
        elif step == "evaluate":
            rc = run([py, "-m", "src.validation.evaluate_labels"], env=env)
        elif step == "stats":
            rc = run([py, "-m", "src.stats.stats_tests"], env=env)
        elif step == "model":
            rc = run([py, "-m", "src.model.train_model"], env=env)
        elif step == "report":
            rc = run([py, "-m", "src.report.build_report"], env=env)
        timings[step] = time.time() - t0
        if rc != 0:
            if step in OPTIONAL:
                warnings.append(f"Optional step '{step}' failed (exit {rc}); continuing.")
                continue
            sys.exit(f"\nStep '{step}' failed (exit code {rc}). Fix the error above, then resume with: "
                     f"python run_all.py --from {step}")

    print(f"\n{'=' * 70}\nDONE")
    for s, t in timings.items():
        print(f"  {s:<10} {t:8.1f}s")
    for w in warnings:
        print(f"  WARNING: {w}")
    print("\nOpen the dashboard with:  streamlit run dashboard/app.py")


if __name__ == "__main__":
    main()
