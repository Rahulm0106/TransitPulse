-- Idempotent DDL for the Isolation Forest's output. Executed on every
-- run of ml/anomaly_detection.py, same pattern as the rest of the
-- project's *.sql files.
--
-- is_true_anomaly / true_anomaly_type are populated only when a ground
-- truth log is available at evaluation time (simulator/ground_truth/) —
-- they exist here for debugging/demo purposes (so a dashboard or a
-- follow-up query can show "what did the model get right"), not because
-- a real deployment would have ground truth to write.

CREATE SCHEMA IF NOT EXISTS ml;

CREATE TABLE IF NOT EXISTS ml.anomaly_flags (
    bus_id                    TEXT NOT NULL,
    route_id                  TEXT NOT NULL,
    "timestamp"               TIMESTAMPTZ NOT NULL,
    speed_mph                 DOUBLE PRECISION,
    gps_delta_km              DOUBLE PRECISION,
    implied_speed_mph         DOUBLE PRECISION,
    speed_discrepancy         DOUBLE PRECISION,
    seconds_since_prev_event  DOUBLE PRECISION,
    sensor_status_failed      INTEGER,
    sensor_status_changed     INTEGER,
    anomaly_score             DOUBLE PRECISION NOT NULL,
    is_flagged                BOOLEAN NOT NULL,
    is_true_anomaly           BOOLEAN,
    true_anomaly_type         TEXT,
    computed_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (bus_id, "timestamp")
);

CREATE INDEX IF NOT EXISTS idx_anomaly_flags_is_flagged ON ml.anomaly_flags (is_flagged);
CREATE INDEX IF NOT EXISTS idx_anomaly_flags_route_id ON ml.anomaly_flags (route_id);
