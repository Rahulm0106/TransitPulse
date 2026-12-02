-- Citywide yearly totals. The latest year is partial, so each row carries the
-- number of months and an average that is comparable across years.

select
    extract(year from month_start)::int as year,
    sum(total_rides) as total_rides,
    count(distinct month_start) as months_of_data,
    round(sum(total_rides)::numeric / count(distinct month_start), 0) as avg_rides_per_month,
    count(distinct route_id) as routes_reporting
from {{ ref('int_ridership_monthly') }}
group by 1
