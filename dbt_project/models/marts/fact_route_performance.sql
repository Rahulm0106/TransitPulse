-- One row per (route_id, event_date): avg speed, event count, and a
-- delay estimate.
--
-- Delay estimate methodology (honest limitation): this project has no
-- GTFS schedule data, so there's no real "scheduled vs actual" delay to
-- compute. Instead, delay is proxied as the shortfall between a given
-- day's average speed and that route's own best-ever observed speed
-- (route_free_flow_speed_mph) — i.e. "how much slower than this route's
-- fastest known day was this one." This is a reasonable stand-in for
-- congestion but is NOT a real schedule-adherence delay metric; treat it
-- as a relative congestion score, not minutes-late.
--
-- The baseline is capped at 65 mph before taking the max, NOT the raw
-- max_speed_mph: staging deliberately leaves impossible_speed anomalies
-- (90-250 mph, see simulator/injectors.py) unfiltered so Phase 7's ML
-- detector can see them, but that means a single anomalous reading would
-- otherwise dominate a route's all-time MAX and wildly inflate every
-- day's delay estimate for that route. 65 mph sits above the simulator's
-- actual physical ceiling for clean readings (45 mph, see
-- simulator/fleet.py) and below the anomaly injection floor (90 mph), so
-- capping there excludes anomalies from the baseline without touching
-- max_speed_mph itself, which still reports the true unfiltered max.

with route_speed as (

    select * from {{ ref('int_route_speed_summary') }}

),

with_baseline as (

    select
        *,
        max(least(max_speed_mph, 65)) over (partition by route_id) as route_free_flow_speed_mph
    from route_speed

),

final as (

    select
        route_id,
        event_date,
        event_count,
        active_bus_count,
        avg_speed_mph,
        min_speed_mph,
        max_speed_mph,
        stddev_speed_mph,
        route_free_flow_speed_mph,
        greatest(route_free_flow_speed_mph - avg_speed_mph, 0) as delay_estimate_mph,
        case
            when route_free_flow_speed_mph > 0
                then greatest(route_free_flow_speed_mph - avg_speed_mph, 0) / route_free_flow_speed_mph
            else 0
        end as delay_pct
    from with_baseline

)

select * from final
