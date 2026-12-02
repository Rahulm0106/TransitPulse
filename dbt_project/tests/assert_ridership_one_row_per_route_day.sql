-- Fails if any route has two rows for the same day.
select route_id, ride_date, count(*) as n
from {{ ref('stg_ridership_daily') }}
group by 1, 2
having count(*) > 1
