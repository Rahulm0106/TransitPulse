-- Citywide and per-route monthly ridership, with change against the same
-- month a year earlier and against the same month in 2019 (pre-pandemic).

with by_route as (

    select * from {{ ref('int_ridership_monthly') }}

),

with_prior as (

    select
        r.*,
        y.total_rides as total_rides_prior_year,
        p.avg_weekday_rides as avg_weekday_rides_2019
    from by_route r
    left join by_route y
        on y.route_id = r.route_id and y.month_start = (r.month_start - interval '1 year')::date
    left join by_route p
        on p.route_id = r.route_id
        and p.month_start = make_date(2019, extract(month from r.month_start)::int, 1)

)

select
    route_id,
    month_start,
    total_rides,
    service_days,
    avg_weekday_rides,
    avg_saturday_rides,
    avg_sunday_rides,
    total_rides_prior_year,
    case when total_rides_prior_year > 0
        then round((total_rides::numeric / total_rides_prior_year - 1), 4) end as yoy_change,
    case when avg_weekday_rides_2019 > 0
        then round((avg_weekday_rides / avg_weekday_rides_2019)::numeric, 4) end as weekday_vs_2019
from with_prior
