"""Expectation suite definitions for the raw and mart layers.

Severity convention: `severity="critical"` (the default for every
expectation below except the freshness check) marks an expectation whose
failure should fail the pipeline; `severity="warning"` marks one that
should only alert. Great Expectations' own checkpoint/validation
`.success` does NOT distinguish severities — a single failing warning
still flips it to False — so run_checkpoint.py does that filtering
itself by reading each expectation result's severity directly.
"""

import great_expectations as gx
from great_expectations import expectations as gxe

# Deliberately wider than the simulator's actual route footprint —
# matches simulator/injectors.py's CHICAGO_BOUNDS exactly. Keep these two
# in sync if either changes.
CHICAGO_LAT_MIN, CHICAGO_LAT_MAX = 41.60, 42.05
CHICAGO_LON_MIN, CHICAGO_LON_MAX = -87.95, -87.50

FRESHNESS_MAX_MINUTES = 5


def add_raw_vehicle_events_suites(context, data_source):
    """Two suites against raw.raw_vehicle_events: structural/range checks
    on the table directly, and a freshness check via a query asset (since
    ingestion lag isn't a plain column)."""
    asset = data_source.add_table_asset(
        name="raw_vehicle_events", table_name="raw_vehicle_events", schema_name="raw"
    )
    batch_def = asset.add_batch_definition_whole_table("raw_vehicle_events_whole_table")

    suite = context.suites.add(gx.ExpectationSuite(name="raw_vehicle_events"))
    suite.add_expectation(gxe.ExpectColumnValuesToNotBeNull(column="latitude"))
    suite.add_expectation(gxe.ExpectColumnValuesToNotBeNull(column="longitude"))

    # mostly=0.97, not a strict 1.0: raw.raw_vehicle_events deliberately
    # contains gps_jump/impossible_speed anomalies at a low background
    # rate (Phase 2's architecture lets them through on purpose, for
    # Phase 7's ML detector) — a *strict* bound check would fail on
    # essentially every normal run at the default 2% anomaly rate. 0.97
    # comfortably absorbs that expected ~0.5-1% baseline noise per check
    # while still tripping hard on a real spike (e.g. the gate test's
    # elevated anomaly rate), which is the actual point of this check.
    suite.add_expectation(
        gxe.ExpectColumnValuesToBeBetween(
            column="latitude", min_value=CHICAGO_LAT_MIN, max_value=CHICAGO_LAT_MAX, mostly=0.97
        )
    )
    suite.add_expectation(
        gxe.ExpectColumnValuesToBeBetween(
            column="longitude", min_value=CHICAGO_LON_MIN, max_value=CHICAGO_LON_MAX, mostly=0.97
        )
    )
    suite.add_expectation(
        gxe.ExpectColumnValuesToBeBetween(column="speed_mph", min_value=0, max_value=90, mostly=0.97)
    )
    # Uniqueness stays strict: Glue's intra-batch dedup + the warehouse's
    # own upsert PK mean a violation here would be a real bug, never
    # expected background noise.
    suite.add_expectation(gxe.ExpectCompoundColumnsToBeUnique(column_list=["bus_id", "timestamp"]))

    # Freshness: severity=warning. A breach is worth alerting on, but
    # unlike the checks above it doesn't necessarily mean anything is
    # broken — it may just mean the simulator hasn't run recently, which
    # is normal for a demo project sitting idle between phases.
    freshness_asset = data_source.add_query_asset(
        name="raw_vehicle_events_lag",
        query="""
            SELECT *, EXTRACT(EPOCH FROM (loaded_at - "timestamp")) / 60.0 AS ingestion_lag_minutes
            FROM raw.raw_vehicle_events
        """,
    )
    freshness_batch_def = freshness_asset.add_batch_definition_whole_table("raw_vehicle_events_lag_whole_table")
    freshness_suite = context.suites.add(gx.ExpectationSuite(name="raw_vehicle_events_freshness"))
    freshness_suite.add_expectation(
        gxe.ExpectColumnValuesToBeBetween(
            column="ingestion_lag_minutes",
            min_value=None,
            max_value=FRESHNESS_MAX_MINUTES,
            mostly=0.95,
            severity="warning",
        )
    )

    return [(suite, batch_def), (freshness_suite, freshness_batch_def)]


def add_marts_suites(context, data_source):
    """fact_route_performance and fact_vehicle_health: row count sanity,
    no negative delays/downtime, and referential integrity against the
    dim tables.

    The referential integrity checks are query assets (GE has no native
    cross-table FK expectation the way dbt's `relationships` test does):
    each counts orphaned fact rows whose key doesn't exist in the
    corresponding dim table and expects that count to be zero. This is
    intentional defense-in-depth alongside dbt's own `relationships`
    tests, not pure duplication — it would catch a fact table written by
    anything other than `dbt build` (a manual UPDATE, a different tool)
    that dbt's own tests never ran against.
    """
    results = []

    route_perf_asset = data_source.add_table_asset(
        name="fact_route_performance", table_name="fact_route_performance", schema_name="marts"
    )
    route_perf_batch_def = route_perf_asset.add_batch_definition_whole_table("fact_route_performance_whole_table")
    route_perf_suite = context.suites.add(gx.ExpectationSuite(name="fact_route_performance"))
    route_perf_suite.add_expectation(gxe.ExpectTableRowCountToBeBetween(min_value=1))
    route_perf_suite.add_expectation(gxe.ExpectColumnValuesToBeBetween(column="delay_estimate_mph", min_value=0))
    results.append((route_perf_suite, route_perf_batch_def))

    vehicle_health_asset = data_source.add_table_asset(
        name="fact_vehicle_health", table_name="fact_vehicle_health", schema_name="marts"
    )
    vehicle_health_batch_def = vehicle_health_asset.add_batch_definition_whole_table("fact_vehicle_health_whole_table")
    vehicle_health_suite = context.suites.add(gx.ExpectationSuite(name="fact_vehicle_health"))
    vehicle_health_suite.add_expectation(gxe.ExpectTableRowCountToBeBetween(min_value=1))
    vehicle_health_suite.add_expectation(
        gxe.ExpectColumnValuesToBeBetween(column="total_estimated_downtime_minutes", min_value=0)
    )
    results.append((vehicle_health_suite, vehicle_health_batch_def))

    orphan_routes_asset = data_source.add_query_asset(
        name="fact_route_performance_orphans",
        query="""
            SELECT f.* FROM marts.fact_route_performance f
            LEFT JOIN marts.dim_routes d ON f.route_id = d.route_id
            WHERE d.route_id IS NULL
        """,
    )
    orphan_routes_batch_def = orphan_routes_asset.add_batch_definition_whole_table(
        "fact_route_performance_orphans_whole_table"
    )
    orphan_routes_suite = context.suites.add(gx.ExpectationSuite(name="fact_route_performance_referential_integrity"))
    orphan_routes_suite.add_expectation(gxe.ExpectTableRowCountToEqual(value=0))
    results.append((orphan_routes_suite, orphan_routes_batch_def))

    orphan_vehicles_asset = data_source.add_query_asset(
        name="fact_vehicle_health_orphans",
        query="""
            SELECT f.* FROM marts.fact_vehicle_health f
            LEFT JOIN marts.dim_vehicles d ON f.bus_id = d.bus_id
            WHERE d.bus_id IS NULL
        """,
    )
    orphan_vehicles_batch_def = orphan_vehicles_asset.add_batch_definition_whole_table(
        "fact_vehicle_health_orphans_whole_table"
    )
    orphan_vehicles_suite = context.suites.add(gx.ExpectationSuite(name="fact_vehicle_health_referential_integrity"))
    orphan_vehicles_suite.add_expectation(gxe.ExpectTableRowCountToEqual(value=0))
    results.append((orphan_vehicles_suite, orphan_vehicles_batch_def))

    return results
