-- Singular test: fails if any (bus_id, event_date) pair appears more than once.

select
    bus_id,
    event_date,
    count(*) as row_count
from {{ ref('int_sensor_health_events') }}
group by 1, 2
having count(*) > 1
