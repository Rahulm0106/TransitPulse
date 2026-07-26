-- Idempotent DDL for the geospatial delay-zone output table. Executed on
-- every run of geospatial/route_delay_analysis.py, same pattern as
-- ingestion/sql/raw_vehicle_events.sql.

CREATE SCHEMA IF NOT EXISTS geospatial;

-- route_baseline_speed_mph is NOT the same metric as
-- marts.fact_route_performance.route_free_flow_speed_mph — that mart
-- value is a MAX()-based anomaly guard-rail (capped at 65mph to exclude
-- impossible_speed readings from an aggregate), whereas this is a 90th-
-- percentile of GPS-displacement-derived segment speed, a genuine
-- free-flow proxy. See docs/geospatial.md for why they differ and why
-- reusing the mart's value here would misclassify almost every segment
-- as severely delayed.
CREATE TABLE IF NOT EXISTS geospatial.route_delay_zones (
    zone_id                   TEXT PRIMARY KEY,
    route_id                  TEXT NOT NULL,
    bus_id                    TEXT NOT NULL,
    point_count               INTEGER NOT NULL,
    segment_speed_mph         DOUBLE PRECISION NOT NULL,
    route_baseline_speed_mph  DOUBLE PRECISION NOT NULL,
    delay_score               DOUBLE PRECISION NOT NULL,
    delay_band                TEXT NOT NULL,
    start_timestamp           TIMESTAMPTZ NOT NULL,
    end_timestamp             TIMESTAMPTZ NOT NULL,
    computed_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    geom                      geometry(LineString, 4326) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_route_delay_zones_route_id
    ON geospatial.route_delay_zones (route_id);

CREATE INDEX IF NOT EXISTS idx_route_delay_zones_delay_band
    ON geospatial.route_delay_zones (delay_band);

CREATE INDEX IF NOT EXISTS idx_route_delay_zones_geom
    ON geospatial.route_delay_zones USING GIST (geom);
