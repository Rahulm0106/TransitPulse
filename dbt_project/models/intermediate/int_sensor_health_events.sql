-- One row per (bus_id, event_date): sensor status counts and an
-- estimated downtime for that bus on that day. Feeds fact_vehicle_health.
--
-- Downtime heuristic: there's no real outage-window data (start/end
-- timestamps of a failure), so we attribute the time gap immediately
-- preceding a 'failed' reading as downtime, on the assumption that
-- sensor_status persists until the next reading changes it. This is an
-- honest approximation, not a measured duration — document it as such
-- wherever this metric is surfaced downstream.

with events as (

    select * from {{ ref('stg_vehicle_events') }}

),

with_gaps as (

    select
        *,
        extract(epoch from (
            event_timestamp - lag(event_timestamp) over (
                partition by bus_id order by event_timestamp
            )
        )) as seconds_since_prev_event
    from events

),

sensor_health as (

    select
        bus_id,
        route_id,
        date_trunc('day', event_timestamp)::date as event_date,
        count(*) as event_count,
        count(*) filter (where sensor_status = 'ok') as ok_count,
        count(*) filter (where sensor_status = 'degraded') as degraded_count,
        count(*) filter (where sensor_status = 'failed') as failed_count,
        coalesce(
            sum(seconds_since_prev_event) filter (where sensor_status = 'failed'),
            0
        ) / 60.0 as estimated_downtime_minutes,
        max(event_timestamp) as last_seen_at,
        max(odometer_km) as max_odometer_km
    from with_gaps
    group by 1, 2, 3

)

select * from sensor_health
