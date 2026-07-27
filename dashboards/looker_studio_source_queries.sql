-- Looker Studio data source queries for the stakeholder-facing dashboard
-- (Phase 9). Each query is business-framed on purpose: raw engineering
-- column names (delay_pct, sensor_failure_rate) are renamed and, where
-- useful, pre-bucketed into plain-language categories (performance_status,
-- health_status, data_confidence_rating) directly in SQL — a non-technical
-- stakeholder should never need to know what a "0.4 delay_pct" means, and
-- pre-bucketing in SQL keeps Looker Studio's own report simpler (no
-- calculated fields needed just to make a value readable).
--
-- Setup: in Looker Studio, add a PostgreSQL data source, choose "Custom
-- Query", and paste each query below in individually (one data source per
-- query). See docs/looker_studio_setup_guide.md for the full click-by-click
-- walkthrough, including how to point Looker Studio at this database at
-- all (it can't reach a local Docker Postgres directly).


-- =============================================================================
-- 1. ROUTE PERFORMANCE SUMMARY
-- Grain: one row per (route, date). Feeds: a route leaderboard/ranking
-- table, a trend line of delay over time, and a scorecard for "on-time %
-- of routes".
-- =============================================================================
SELECT
    f.route_id,
    f.event_date,
    d.total_vehicle_count                                  AS fleet_size_on_route,
    f.active_bus_count,
    f.event_count                                           AS telemetry_events,
    ROUND(f.avg_speed_mph::numeric, 1)                      AS avg_speed_mph,
    ROUND(f.route_free_flow_speed_mph::numeric, 1)          AS free_flow_speed_mph,
    ROUND(f.delay_estimate_mph::numeric, 1)                 AS delay_estimate_mph,
    ROUND((f.delay_pct * 100)::numeric, 1)                  AS delay_pct,
    CASE
        WHEN f.delay_pct < 0.20 THEN 'On Time'
        WHEN f.delay_pct < 0.40 THEN 'Minor Delay'
        ELSE 'Major Delay'
    END                                                      AS performance_status
FROM marts.fact_route_performance f
LEFT JOIN marts.dim_routes d ON f.route_id = d.route_id
ORDER BY f.event_date, f.route_id;


-- =============================================================================
-- 2. VEHICLE HEALTH SUMMARY
-- Grain: one row per bus (lifetime aggregate). Feeds: a fleet health table,
-- a "buses at risk" scorecard, and a health-status breakdown chart.
-- =============================================================================
SELECT
    h.bus_id,
    h.route_id,
    h.total_event_count,
    h.total_failed_count,
    ROUND((h.sensor_failure_rate * 100)::numeric, 1)         AS sensor_failure_rate_pct,
    ROUND(h.total_estimated_downtime_minutes::numeric, 1)    AS estimated_downtime_minutes,
    v.latest_sensor_status,
    ROUND(v.latest_odometer_km::numeric, 1)                  AS odometer_km,
    h.last_seen_at,
    CASE
        WHEN h.sensor_failure_rate >= 0.05 THEN 'At Risk'
        WHEN h.sensor_failure_rate >= 0.02 THEN 'Watch'
        ELSE 'Healthy'
    END                                                       AS health_status
FROM marts.fact_vehicle_health h
LEFT JOIN marts.dim_vehicles v ON h.bus_id = v.bus_id
ORDER BY h.sensor_failure_rate DESC;


-- =============================================================================
-- 3. DELAY HOTSPOT SUMMARY
-- Grain: one row per geospatial delay zone (Phase 6). Feeds: a geo/bubble
-- map of congestion hotspots. lat/lon are extracted from each zone's
-- LineString centroid, since Looker Studio's geo charts plot points, not
-- line geometries — a raw `geom` column wouldn't render.
-- =============================================================================
SELECT
    zone_id,
    route_id,
    bus_id,
    delay_band,
    ROUND(delay_score::numeric, 2)               AS delay_score,
    ROUND(segment_speed_mph::numeric, 1)         AS segment_speed_mph,
    ROUND(route_baseline_speed_mph::numeric, 1)  AS route_baseline_speed_mph,
    ST_Y(ST_Centroid(geom))                       AS latitude,
    ST_X(ST_Centroid(geom))                       AS longitude,
    start_timestamp,
    end_timestamp
FROM geospatial.route_delay_zones
ORDER BY delay_score DESC;


-- =============================================================================
-- 4. DATA QUALITY / TRUST SUMMARY
-- Grain: one row per pipeline health snapshot (Phase 5/8), i.e. roughly one
-- per DAG run. Feeds: a small "can you trust this dashboard right now"
-- panel — an unusual but deliberate inclusion for a stakeholder dashboard;
-- see docs/case_study_business_question.md for why it's worth including.
-- =============================================================================
SELECT
    run_at,
    ROUND(pipeline_freshness_minutes::numeric, 1)  AS data_freshness_minutes,
    raw_row_count                                   AS total_events_ingested,
    glue_quarantine_count                           AS total_events_rejected,
    ROUND(pct_missing_gps_events::numeric, 2)      AS pct_missing_gps,
    ge_last_run_success                             AS quality_checks_passed,
    ge_validation_failure_count                     AS quality_checks_failed_count,
    CASE
        WHEN ge_last_run_success AND pct_missing_gps_events < 2 THEN 'High Confidence'
        WHEN ge_last_run_success THEN 'Medium Confidence'
        ELSE 'Needs Review'
    END                                              AS data_confidence_rating
FROM quality.pipeline_health_snapshots
ORDER BY run_at DESC;
