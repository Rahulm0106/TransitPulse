-- One row per bus, aggregated across its full history: sensor failure
-- rate, estimated downtime, and last-seen timestamp.

with sensor_health as (

    select * from {{ ref('int_sensor_health_events') }}

),

per_bus as (

    select
        bus_id,
        -- route_id is stable per bus in this fleet model; take the most
        -- recently observed value defensively, in case that ever changes.
        (array_agg(route_id order by event_date desc))[1] as route_id,
        sum(event_count) as total_event_count,
        sum(ok_count) as total_ok_count,
        sum(degraded_count) as total_degraded_count,
        sum(failed_count) as total_failed_count,
        sum(estimated_downtime_minutes) as total_estimated_downtime_minutes,
        max(last_seen_at) as last_seen_at,
        max(max_odometer_km) as latest_odometer_km
    from sensor_health
    group by 1

),

final as (

    select
        bus_id,
        route_id,
        total_event_count,
        total_failed_count,
        case
            when total_event_count > 0
                then total_failed_count::float / total_event_count
            else 0
        end as sensor_failure_rate,
        total_estimated_downtime_minutes,
        last_seen_at,
        latest_odometer_km
    from per_bus

)

select * from final
