-- Singular test: fails if any (route_id, event_date) pair appears more than once.

select
    route_id,
    event_date,
    count(*) as row_count
from {{ ref('int_route_speed_summary') }}
group by 1, 2
having count(*) > 1
