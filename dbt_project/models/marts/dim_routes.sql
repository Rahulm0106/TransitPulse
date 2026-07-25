-- One row per route. There's no separate GTFS routes.txt-style reference
-- table in this project, so the dimension is derived directly from
-- observed events rather than loaded from a source system.

with events as (

    select * from {{ ref('stg_vehicle_events') }}

),

routes as (

    select
        route_id,
        min(event_timestamp) as first_seen_at,
        max(event_timestamp) as last_seen_at,
        count(*) as total_event_count,
        count(distinct bus_id) as total_vehicle_count
    from events
    group by 1

)

select * from routes
