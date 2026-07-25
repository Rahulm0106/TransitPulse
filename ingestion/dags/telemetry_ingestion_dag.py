"""Telemetry ingestion DAG.

sense_new_files -> run_glue_job -> validate_row_counts -> load_to_warehouse
    -> trigger_dbt_run (stub) -> check_quarantine_rate

Manually triggered for now (schedule=None) so gate-testing behavior stays
predictable; a real deployment would run this on an interval (e.g. every
5 minutes) or via an S3-event-driven trigger — see docs/aws_glue_notes.md.

load_to_warehouse only loads this run's newly-written bronze files (from
run_glue_job's summary), not the whole bronze/ directory — the warehouse
loader's own UPSERT keeps that idempotent regardless, but scoping to new
files avoids redundant work on every run. See
ingestion/load_to_warehouse.py.

trigger_dbt_run is a stub until Phase 4 wires a real `dbt build` task in
its place. Note the quality gate (check_quarantine_rate) currently runs
*after* the stub, matching the order given in the project's Phase 2 spec;
once Phase 4 makes the dbt trigger real, consider moving the quality gate
before it, so a bad batch doesn't get transformed.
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

PROJECT_ROOT = os.environ.get("TRANSITPULSE_PROJECT_ROOT", "/opt/airflow/transitpulse")
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ingestion.glue_job import process_batch  # noqa: E402
from ingestion.load_to_warehouse import load as load_warehouse  # noqa: E402
from ingestion.state import find_new_files  # noqa: E402

RAW_DIR = os.path.join(PROJECT_ROOT, "raw")
BRONZE_DIR = os.path.join(PROJECT_ROOT, "bronze")
QUARANTINE_DIR = os.path.join(PROJECT_ROOT, "quarantine")
BOOKMARK_PATH = os.path.join(PROJECT_ROOT, "ingestion", "state", "bookmark.json")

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

    @task
    def trigger_dbt_run(summary: dict) -> dict:
        # Stub — Phase 4 replaces this with a real `dbt build` trigger
        # (BashOperator, or DbtCloudRunJobOperator for dbt Cloud).
        rows_loaded = summary["warehouse_load"]["rows_upserted"]
        logger.info("[stub] would trigger `dbt build` now that raw.raw_vehicle_events has %d new/updated rows", rows_loaded)
        return summary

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
    dbt_summary = trigger_dbt_run(loaded_summary)
    check_quarantine_rate(dbt_summary)


telemetry_ingestion_dag()
