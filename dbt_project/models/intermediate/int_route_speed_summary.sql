-- One row per (route_id, event_date): speed distribution and activity
-- for that route on that day. Feeds fact_route_performance's delay
-- estimate.

with events as (

    select * from {{ ref('stg_vehicle_events') }}

),

route_speed_summary as (

    select
        route_id,
        date_trunc('day', event_timestamp)::date as event_date,
        count(*) as event_count,
        count(distinct bus_id) as active_bus_count,
        avg(speed_mph) as avg_speed_mph,
        min(speed_mph) as min_speed_mph,
        max(speed_mph) as max_speed_mph,
        stddev_samp(speed_mph) as stddev_speed_mph
    from events
    group by 1, 2

)

select * from route_speed_summary
