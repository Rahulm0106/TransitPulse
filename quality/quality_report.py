"""Summarizes pipeline health for downstream dashboards (Grafana, Phase 8):
pipeline freshness, % of events quarantined for missing GPS coordinates,
and validation failure counts from both the Glue-style job and the latest
Great Expectations checkpoint run.

"% missing GPS events" is approximated as (quarantined-for-null-lat/lon
count) / (quarantined count + current raw row count) — a lifetime-ish
proxy, not a strict per-run rate, since this script has no direct access
to any single DAG run's exact record counts. Good enough for a health
trend, not meant as an audited metric.

Writes to three places on every run:
  - quality/results/quality_report_latest.json (overwritten)
  - quality/results/quality_report_history.csv (appended)
  - quality.pipeline_health_snapshots in Postgres (appended) — this is
    what Grafana's "Pipeline Health" dashboard (Phase 8) actually
    queries. Grafana has no good native way to read a local flat file
    without an extra plugin and a volume mount into the Grafana
    container; every other phase's output already lives in Postgres, so
    this does too, and the JSON/CSV stay for quick CLI inspection.

Usage:
    python -m quality.quality_report
"""

import csv
import glob
import json
import os
from datetime import datetime, timezone

from sqlalchemy import create_engine, text

from quality.connection import get_connection_string

DDL_PATH = os.path.join(os.path.dirname(__file__), "sql", "pipeline_health_snapshots.sql")

# Absolute by default (project root = parent of quality/), not a bare
# "quarantine" relative path — this script is called as a plain Python
# function from inside an Airflow @task (see
# ingestion/dags/telemetry_ingestion_dag.py's generate_quality_report),
# where the worker process's cwd isn't guaranteed to be the project root.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUARANTINE_DIR = os.environ.get("QUARANTINE_DIR", os.path.join(_PROJECT_ROOT, "quarantine"))
CHECKPOINT_RESULT_PATH = os.path.join(os.path.dirname(__file__), "results", "latest_checkpoint_result.json")
LATEST_JSON_PATH = os.path.join(os.path.dirname(__file__), "results", "quality_report_latest.json")
HISTORY_CSV_PATH = os.path.join(os.path.dirname(__file__), "results", "quality_report_history.csv")

CSV_FIELDS = [
    "run_at",
    "pipeline_freshness_minutes",
    "raw_row_count",
    "glue_quarantine_count",
    "pct_missing_gps_events",
    "ge_last_run_at",
    "ge_last_run_success",
    "ge_validation_failure_count",
    "last_successful_dag_run_at",
]


def _pipeline_freshness_minutes(engine):
    with engine.connect() as conn:
        row = conn.execute(text("SELECT max(loaded_at), count(*) FROM raw.raw_vehicle_events")).first()
    last_loaded_at, row_count = row[0], row[1]
    if last_loaded_at is None:
        return None, 0
    now = datetime.now(timezone.utc)
    freshness_minutes = (now - last_loaded_at).total_seconds() / 60.0
    return freshness_minutes, row_count


def _quarantine_stats(quarantine_dir):
    total = 0
    missing_gps = 0
    for path in glob.glob(os.path.join(quarantine_dir, "*.jsonl")):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                total += 1
                record = json.loads(line)
                detail = (record.get("reason_detail") or "").lower()
                if detail.startswith("latitude:") or detail.startswith("longitude:"):
                    missing_gps += 1
    return total, missing_gps


def _latest_checkpoint_result():
    if not os.path.exists(CHECKPOINT_RESULT_PATH):
        return None
    with open(CHECKPOINT_RESULT_PATH) as f:
        return json.load(f)


def _last_successful_dag_run_at():
    """Queries Airflow's own metadata database for the last successful
    telemetry_ingestion run — reuses AIRFLOW__DATABASE__SQL_ALCHEMY_CONN,
    which is already set in the Airflow container's environment (see
    docker-compose.yml), rather than duplicating those credentials under
    a new name. Returns None outside the Airflow container (e.g. host-
    side CLI runs), where that env var won't be set — a missing "last
    successful run" field is a reasonable degradation for that context.
    """
    conn_str = os.environ.get("AIRFLOW__DATABASE__SQL_ALCHEMY_CONN")
    if not conn_str:
        return None
    try:
        airflow_engine = create_engine(conn_str)
        with airflow_engine.connect() as conn:
            row = conn.execute(text(
                "SELECT max(end_date) FROM dag_run "
                "WHERE dag_id = 'telemetry_ingestion' AND state = 'success'"
            )).first()
        return row[0] if row else None
    except Exception:
        return None


def build_report():
    engine = create_engine(get_connection_string())
    freshness_minutes, raw_row_count = _pipeline_freshness_minutes(engine)
    quarantine_total, missing_gps_count = _quarantine_stats(QUARANTINE_DIR)

    total_processed = quarantine_total + raw_row_count
    pct_missing_gps = (missing_gps_count / total_processed * 100) if total_processed else 0.0

    checkpoint_result = _latest_checkpoint_result()
    last_successful_dag_run_at = _last_successful_dag_run_at()

    return {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_freshness_minutes": round(freshness_minutes, 2) if freshness_minutes is not None else None,
        "raw_row_count": raw_row_count,
        "glue_quarantine_count": quarantine_total,
        "pct_missing_gps_events": round(pct_missing_gps, 3),
        "ge_last_run_at": checkpoint_result["run_at"] if checkpoint_result else None,
        "ge_last_run_success": checkpoint_result["success"] if checkpoint_result else None,
        "ge_validation_failure_count": checkpoint_result["total_failed"] if checkpoint_result else None,
        "last_successful_dag_run_at": last_successful_dag_run_at.isoformat() if last_successful_dag_run_at else None,
    }


def write_report(report):
    os.makedirs(os.path.dirname(LATEST_JSON_PATH), exist_ok=True)

    with open(LATEST_JSON_PATH, "w") as f:
        json.dump(report, f, indent=2, default=str)

    file_exists = os.path.exists(HISTORY_CSV_PATH)
    with open(HISTORY_CSV_PATH, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(report)


def _ensure_schema(engine):
    with open(DDL_PATH) as f:
        ddl = f.read()
    with engine.begin() as conn:
        for statement in ddl.split(";"):
            statement = statement.strip()
            if statement:
                conn.execute(text(statement))


def write_to_postgres(report):
    """Appends one row — this table is a history, not a rebuilt snapshot
    (unlike most of this project's other Postgres outputs), so no
    TRUNCATE here."""
    engine = create_engine(get_connection_string())
    _ensure_schema(engine)
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO quality.pipeline_health_snapshots (
                    run_at, pipeline_freshness_minutes, raw_row_count,
                    glue_quarantine_count, pct_missing_gps_events,
                    ge_last_run_at, ge_last_run_success, ge_validation_failure_count,
                    last_successful_dag_run_at
                ) VALUES (
                    :run_at, :pipeline_freshness_minutes, :raw_row_count,
                    :glue_quarantine_count, :pct_missing_gps_events,
                    :ge_last_run_at, :ge_last_run_success, :ge_validation_failure_count,
                    :last_successful_dag_run_at
                )
            """),
            report,
        )


def main():
    report = build_report()
    write_report(report)
    write_to_postgres(report)
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
