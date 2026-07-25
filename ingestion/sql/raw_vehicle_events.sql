-- Warehouse DDL for the raw layer. Idempotent (CREATE ... IF NOT EXISTS
-- throughout) so ingestion/load_to_warehouse.py can run this on every
-- invocation without needing a separate migration step.
--
-- Primary key (bus_id, timestamp) is what makes the loader's upsert
-- idempotent: re-loading the same bronze rows updates in place instead of
-- inserting duplicates. This is also exactly the uniqueness constraint
-- Phase 5's Great Expectations suite checks for at the row-quality level.

CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.raw_vehicle_events (
    bus_id        TEXT NOT NULL,
    route_id      TEXT NOT NULL,
    latitude      DOUBLE PRECISION NOT NULL,
    longitude     DOUBLE PRECISION NOT NULL,
    speed_mph     DOUBLE PRECISION NOT NULL,
    heading       DOUBLE PRECISION NOT NULL,
    "timestamp"   TIMESTAMPTZ NOT NULL,
    sensor_status TEXT NOT NULL,
    odometer_km   DOUBLE PRECISION NOT NULL,
    source_file   TEXT,
    loaded_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (bus_id, "timestamp")
);

CREATE INDEX IF NOT EXISTS idx_raw_vehicle_events_route_id
    ON raw.raw_vehicle_events (route_id);

CREATE INDEX IF NOT EXISTS idx_raw_vehicle_events_timestamp
    ON raw.raw_vehicle_events ("timestamp");
