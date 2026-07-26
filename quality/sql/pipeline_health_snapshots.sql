-- Append-only history of quality/quality_report.py's output — one row
-- per run. Grafana's "Pipeline Health" dashboard queries this table
-- directly, rather than reading the JSON/CSV files that script also
-- writes: Grafana has no good native way to read a local flat file
-- without an extra plugin and a volume mount into the Grafana
-- container, whereas every other phase's output already lives in
-- Postgres and Grafana already has a native datasource for it. The
-- JSON/CSV output stays too (still useful for quick CLI inspection),
-- this table is the addition, not a replacement.

CREATE SCHEMA IF NOT EXISTS quality;

CREATE TABLE IF NOT EXISTS quality.pipeline_health_snapshots (
    id                          SERIAL PRIMARY KEY,
    run_at                      TIMESTAMPTZ NOT NULL,
    pipeline_freshness_minutes  DOUBLE PRECISION,
    raw_row_count               INTEGER NOT NULL,
    glue_quarantine_count       INTEGER NOT NULL,
    pct_missing_gps_events      DOUBLE PRECISION NOT NULL,
    ge_last_run_at              TIMESTAMPTZ,
    ge_last_run_success         BOOLEAN,
    ge_validation_failure_count INTEGER,
    last_successful_dag_run_at  TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_pipeline_health_snapshots_run_at
    ON quality.pipeline_health_snapshots (run_at);
