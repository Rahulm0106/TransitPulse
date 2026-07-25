-- One row per bus: current-state snapshot (latest sensor status,
-- latest odometer reading, current route) plus lifetime activity dates.
--
-- `select distinct on` is Postgres-specific syntax for "latest row per
-- group" — a BigQuery/Snowflake port would rewrite this with
-- `qualify row_number() over (partition by bus_id order by event_timestamp desc) = 1`
-- instead (see docs/warehouse_portability.md).

with events as (

    select * from {{ ref('stg_vehicle_events') }}

),

latest_event as (

    select distinct on (bus_id)
        bus_id,
        route_id,
        sensor_status as latest_sensor_status,
        event_timestamp as last_seen_at,
        odometer_km as latest_odometer_km
    from events
    order by bus_id, event_timestamp desc

),

vehicle_stats as (

    select
        bus_id,
        min(event_timestamp) as first_seen_at,
        count(*) as total_event_count
    from events
    group by 1

)

select
    v.bus_id,
    l.route_id,
    v.first_seen_at,
    l.last_seen_at,
    v.total_event_count,
    l.latest_sensor_status,
    l.latest_odometer_km
from vehicle_stats v
inner join latest_event l using (bus_id)
