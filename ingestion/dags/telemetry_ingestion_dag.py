"""Telemetry ingestion DAG.

sense_new_files -> run_glue_job -> validate_row_counts -> load_to_warehouse
    -> run_dbt_build -> run_ge_checkpoint -> generate_quality_report
    -> check_quarantine_rate

Manually triggered for now (schedule=None) so gate-testing behavior stays
predictable; a real deployment would run this on an interval (e.g. every
5 minutes) or via an S3-event-driven trigger — see docs/aws_glue_notes.md.

load_to_warehouse only loads this run's newly-written bronze files (from
run_glue_job's summary), not the whole bronze/ directory — the warehouse
loader's own UPSERT keeps that idempotent regardless, but scoping to new
files avoids redundant work on every run. See
ingestion/load_to_warehouse.py.

run_dbt_build and run_ge_checkpoint both shell out to their tool in a
dedicated virtualenv (DBT_VENV_DIR / GE_VENV_DIR, bind-mounted host
directories under docker/) rather than installing dbt-postgres or
great-expectations into this Airflow container's own environment. That's
a deliberate isolation choice, not incidental: Airflow 2.9.3 pins
SQLAlchemy to the 1.4.x line, and sharing one environment with dbt/GE (as
documented in requirements.txt since Phase 0) risks a broken Airflow
install the first time either tool's much larger dependency tree resolves
differently than Airflow's own constraints file expects. Each venv is
created lazily on first use — expect the first run after a fresh
`docker-compose up` to take longer while dbt-postgres/great-expectations
install; every run after that reuses the cached venv.

run_ge_checkpoint (quality/run_checkpoint.py) exits non-zero only on a
CRITICAL-severity expectation failure — see quality/suites.py for which
checks are critical vs warning. generate_quality_report has
trigger_rule="all_done" so it always runs and records the current
quarantine/freshness numbers even when run_ge_checkpoint just failed —
that's the point: the quality report should show the spike, not skip
past it.

Note the quarantine-rate gate (check_quarantine_rate) still runs last,
*after* both dbt build and the GE checkpoint, matching the order given in
the project's Phase 2 spec. Since dbt build and GE are now both real
(not stubs), a bad batch does get transformed and validated before the
quarantine-rate alert fires — worth reconsidering if that ordering ever
matters in practice (e.g. gating dbt/GE on quarantine rate first instead).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import urllib.request
from datetime import datetime, timedelta

from airflow.decorators import dag, task
from airflow.exceptions import AirflowException, AirflowSkipException
from airflow.operators.bash import BashOperator

PROJECT_ROOT = os.environ.get("TRANSITPULSE_PROJECT_ROOT", "/opt/airflow/transitpulse")
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ingestion.glue_job import process_batch  # noqa: E402
from ingestion.load_to_warehouse import load as load_warehouse  # noqa: E402
from ingestion.state import find_new_files  # noqa: E402
from quality.quality_report import build_report, write_report, write_to_postgres as write_quality_report_to_postgres  # noqa: E402

RAW_DIR = os.path.join(PROJECT_ROOT, "raw")
BRONZE_DIR = os.path.join(PROJECT_ROOT, "bronze")
QUARANTINE_DIR = os.path.join(PROJECT_ROOT, "quarantine")
BOOKMARK_PATH = os.path.join(PROJECT_ROOT, "ingestion", "state", "bookmark.json")
DBT_PROJECT_DIR = os.path.join(PROJECT_ROOT, "dbt_project")
DBT_VENV_DIR = os.environ.get("DBT_VENV_DIR", "/opt/airflow/dbt_venv")
DBT_VERSION_SPEC = "dbt-core==1.9.10 dbt-postgres==1.9.1"
GE_VENV_DIR = os.environ.get("GE_VENV_DIR", "/opt/airflow/ge_venv")
GE_VERSION_SPEC = "great-expectations==1.8.1 psycopg2-binary sqlalchemy"

QUARANTINE_RATE_ALERT_THRESHOLD = float(os.environ.get("QUARANTINE_RATE_ALERT_THRESHOLD", "0.05"))

logger = logging.getLogger(__name__)


def send_alert(message: str) -> None:
    """Sends a Slack alert if SLACK_WEBHOOK_URL is configured; always logs.

    See docs/aws_glue_notes.md for wiring a real Slack incoming webhook.
    """
    logger.error("[ALERT] %s", message)
    webhook_url = os.environ.get("SLACK_WEBHOOK_URL")
    if not webhook_url:
        return
    payload = json.dumps({"text": f"[TransitPulse] {message}"}).encode("utf-8")
    req = urllib.request.Request(webhook_url, data=payload, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:  # best-effort alerting; never fail the task over this
        logger.error("Failed to deliver Slack alert: %s", e)


def alert_on_task_failure(context) -> None:
    task_id = context["task_instance"].task_id
    dag_id = context["dag"].dag_id
    send_alert(f"Task {dag_id}.{task_id} failed (run {context['run_id']})")


default_args = {
    "owner": "transitpulse",
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
    "on_failure_callback": alert_on_task_failure,
}


@dag(
    dag_id="telemetry_ingestion",
    description="Validates raw telemetry via the Glue-style job, quarantines defects, "
                "writes bronze Parquet, and alerts if the quarantine rate is too high.",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=default_args,
    tags=["transitpulse", "ingestion"],
)
def telemetry_ingestion_dag():

    @task
    def sense_new_files() -> list[str]:
        new_files = find_new_files(RAW_DIR, BOOKMARK_PATH)
        logger.info("Found %d new raw file(s)", len(new_files))
        if not new_files:
            raise AirflowSkipException("No new raw files to process")
        return new_files

    @task
    def run_glue_job(new_files: list[str]) -> dict:
        summary = process_batch(
            input_files=new_files,
            bronze_dir=BRONZE_DIR,
            quarantine_dir=QUARANTINE_DIR,
            bookmark_path=BOOKMARK_PATH,
        )
        logger.info("Glue job summary: %s", summary)
        return summary

    @task
    def validate_row_counts(summary: dict) -> dict:
        expected = summary["rows_clean"] + summary["rows_quarantined"]
        if expected != summary["rows_in"]:
            raise AirflowException(
                f"Row count mismatch: rows_in={summary['rows_in']} but "
                f"rows_clean+rows_quarantined={expected} — records were silently dropped"
            )
        logger.info(
            "Row counts reconciled: %d in = %d clean + %d quarantined",
            summary["rows_in"], summary["rows_clean"], summary["rows_quarantined"],
        )
        return summary

    @task
    def load_to_warehouse(summary: dict) -> dict:
        result = load_warehouse(bronze_files=summary["bronze_files"])
        logger.info("Warehouse load: %s", result)
        summary = dict(summary)
        summary["warehouse_load"] = result
        return summary

    run_dbt_build = BashOperator(
        task_id="run_dbt_build",
        bash_command=f"""
            set -e
            VENV="{DBT_VENV_DIR}"
            if [ ! -x "$VENV/bin/dbt" ]; then
                echo "Creating isolated dbt virtualenv at $VENV (first run only, ~1-2 min)..."
                python3 -m venv "$VENV"
                "$VENV/bin/pip" install --quiet --upgrade pip
                "$VENV/bin/pip" install --quiet {DBT_VERSION_SPEC}
            fi
            export DBT_PROFILES_DIR="{DBT_PROJECT_DIR}"
            "$VENV/bin/dbt" build --project-dir "{DBT_PROJECT_DIR}"
        """,
    )

    run_ge_checkpoint = BashOperator(
        task_id="run_ge_checkpoint",
        bash_command=f"""
            set -e
            VENV="{GE_VENV_DIR}"
            if [ ! -x "$VENV/bin/python" ]; then
                echo "Creating isolated great_expectations virtualenv at $VENV (first run only, ~1-2 min)..."
                python3 -m venv "$VENV"
                "$VENV/bin/pip" install --quiet --upgrade pip
                "$VENV/bin/pip" install --quiet {GE_VERSION_SPEC}
            fi
            cd "{PROJECT_ROOT}"
            "$VENV/bin/python" -m quality.run_checkpoint
        """,
    )

    @task(trigger_rule="all_done")
    def generate_quality_report() -> dict:
        # all_done: this must run (and record the current numbers) even
        # when run_ge_checkpoint just failed — that's the point of the
        # report, not something to skip past.
        report = build_report()
        write_report(report)
        write_quality_report_to_postgres(report)
        logger.info("Quality report: %s", report)
        return report

    @task
    def check_quarantine_rate(summary: dict) -> None:
        rate = summary["quarantine_rate"]
        logger.info(
            "Quarantine rate: %.2f%% (threshold: %.2f%%)",
            rate * 100, QUARANTINE_RATE_ALERT_THRESHOLD * 100,
        )
        if rate > QUARANTINE_RATE_ALERT_THRESHOLD:
            send_alert(
                f"Quarantine rate {rate:.1%} exceeds threshold {QUARANTINE_RATE_ALERT_THRESHOLD:.1%} "
                f"({summary['rows_quarantined']}/{summary['rows_in']} rows). "
                f"Reasons: {summary['quarantine_reason_counts']}"
            )
            raise AirflowException(
                f"Quarantine rate {rate:.1%} exceeds threshold {QUARANTINE_RATE_ALERT_THRESHOLD:.1%}"
            )

    files = sense_new_files()
    glue_summary = run_glue_job(files)
    validated_summary = validate_row_counts(glue_summary)
    loaded_summary = load_to_warehouse(validated_summary)
    quality_report = generate_quality_report()
    loaded_summary >> run_dbt_build
    run_dbt_build >> run_ge_checkpoint
    run_ge_checkpoint >> quality_report
    quality_report >> check_quarantine_rate(loaded_summary)


telemetry_ingestion_dag()
