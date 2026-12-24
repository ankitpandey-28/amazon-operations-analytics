"""Command line entry point.  Run `python main.py all` for the whole pipeline."""
from __future__ import annotations

import argparse
import sys

import pandas as pd

from src.common.config import PROCESSED, get_logger, reporting_weeks, wbr_weeks, week_start

log = get_logger("main")


def generate(_):
    from src.data_generation import generator
    generator.run()


def clean(_):
    from src.pipeline_data import clean_and_report
    clean_and_report()


def load_db(_):
    from src.common import db
    from src.data_cleaning.cleaner import load_clean
    db.load_tables(load_clean())


def run_sql(_):
    from src.analytics import sql_runner
    from src.common import db
    db.start()
    sql_runner.run()


def pick_weeks(text: str) -> list[pd.Timestamp]:
    if text == "all":
        return list(wbr_weeks())
    if text == "latest":
        return [wbr_weeks()[-1]]
    week = week_start(pd.Timestamp(text))
    if week not in wbr_weeks():
        raise SystemExit(f"No WBR for {text}. Choose a date from {wbr_weeks()[0]:%Y-%m-%d} to {reporting_weeks()[-1] + pd.Timedelta(days=6):%Y-%m-%d}.")
    return [week]


def make_wbr(args):
    from src.pipeline_data import load_fact
    from src.reporting import wbr_files
    from src.wbr import wbr
    wbr_files.run(wbr.build_context(load_fact()), pick_weeks(args.week))


def reports(_):
    """Root cause analysis, insights, Excel workbook, Tableau files, charts and generated docs."""
    from src.data_cleaning import cleaner
    from src.pipeline_data import as_text_dates
    from src.kpi import engine
    from src.reporting import analysis_workbook, docs_writer, insights, tableau_exports, tableau_workbook
    from src.root_cause_analysis import engine as rca
    from src.validation import validator
    from src.wbr import wbr
    data = cleaner.load_clean()
    fact = engine.build_fact(data)
    weekly = engine.weekly_kpis(fact)
    weekly.to_csv(PROCESSED / "weekly_kpis.csv", index=False)
    engine.monthly_kpis(fact).to_csv(PROCESSED / "monthly_kpis.csv", index=False)
    investigations = rca.run_all(fact, weekly)
    items, facts = insights.build(fact, investigations)
    insights.write(items, facts, investigations)
    context = wbr.build_context(fact)
    exports = tableau_exports.build(fact, weekly, [wbr.build(context, w) for w in wbr_weeks()], investigations)
    tableau_exports.write(exports)
    tableau_workbook.write()
    raw = validator.load()
    summary, issues = validator.validate(raw)
    _, _, actions = cleaner.clean(raw)
    after = validator.validate(as_text_dates(data))
    analysis_workbook.write(fact, weekly, items, investigations, (validator.scorecard(raw, summary, issues), validator.scorecard(data, *after), summary, actions))
    docs_writer.write_all(data, fact, weekly, investigations, exports)


def db_command(action):
    def run(_):
        from src.common import db
        getattr(db, action)()
    return run


def everything(args):
    for step in (generate, clean, load_db, run_sql, reports, make_wbr):
        log.info("--- %s", step.__name__)
        step(args)
    log.info("Pipeline finished. Start with reports/business_insights.md and reports/wbr/")


COMMANDS = {
    "all": (everything, "run every step"), "generate": (generate, "create the raw data"), "clean": (clean, "validate and clean"),
    "load-db": (load_db, "load PostgreSQL (starts the private server if needed)"), "sql": (run_sql, "run the 30 business queries"),
    "reports": (reports, "root cause analysis, insights, Excel, Tableau files, docs"), "wbr": (make_wbr, "write weekly business reviews"),
    "db-init": (db_command("init_local"), "create .env and the private database folder"), "db-start": (db_command("start"), "start the private database"),
    "db-stop": (db_command("stop"), "stop the private database"),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="\n".join(f"  {k:<10} {v[1]}" for k, v in COMMANDS.items()))
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--week", help="for wbr and all: 'latest', 'all' or a date such as 2026-10-28")
    args = parser.parse_args()
    args.week = args.week or ("all" if args.command == "all" else "latest")
    try:
        COMMANDS[args.command][0](args)
    except (FileNotFoundError, RuntimeError) as error:
        log.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
