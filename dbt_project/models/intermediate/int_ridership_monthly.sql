-- Monthly ridership per route, split by day type. Averages are per service
-- day so months of different lengths and weekday mixes can be compared.

select
    route_id,
    date_trunc('month', ride_date)::date as month_start,
    sum(rides) as total_rides,
    count(*) as service_days,
    avg(rides) filter (where day_type = 'weekday') as avg_weekday_rides,
    avg(rides) filter (where day_type = 'saturday') as avg_saturday_rides,
    avg(rides) filter (where day_type = 'sunday_holiday') as avg_sunday_rides
from {{ ref('stg_ridership_daily') }}
group by 1, 2
