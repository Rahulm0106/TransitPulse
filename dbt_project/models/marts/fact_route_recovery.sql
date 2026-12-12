-- Pandemic recovery per route: average weekday ridership in 2019 versus the
-- latest 12 months of data. Routes are classified so that routes that
-- stopped running or started after 2019 are not mistaken for decline or growth.

with bounds as (

    select max(ride_date) as last_day from {{ ref('stg_ridership_daily') }}

),

weekday as (

    select s.*, b.last_day
    from {{ ref('stg_ridership_daily') }} s
    cross join bounds b
    where s.day_type = 'weekday'

),

agg as (

    select
        route_id,
        max(ride_date) as last_service_day,
        min(ride_date) as first_service_day,
        avg(rides) filter (where extract(year from ride_date) = 2019) as weekday_2019,
        avg(rides) filter (where extract(year from ride_date) = 2020) as weekday_2020,
        avg(rides) filter (where ride_date > last_day - interval '1 year') as weekday_latest_12m,
        count(*) filter (where extract(year from ride_date) = 2019) as days_2019,
        count(*) filter (where ride_date > last_day - interval '1 year') as days_latest_12m,
        max(last_day) as data_through
    from weekday
    group by 1

)

select
    route_id,
    round(weekday_2019::numeric, 1) as weekday_2019,
    round(weekday_2020::numeric, 1) as weekday_2020,
    round(weekday_latest_12m::numeric, 1) as weekday_latest_12m,
    first_service_day,
    last_service_day,
    data_through,
    case
        when last_service_day < data_through - interval '60 days' and extract(year from last_service_day) < 2019 then 'retired_before_2019'
        when last_service_day < data_through - interval '60 days' then 'discontinued_since_2019'
        when days_2019 < 150 and days_latest_12m >= 150 then 'new_since_2019'
        when days_2019 >= 150 and days_latest_12m >= 150 then 'operating'
        else 'other'
    end as status,
    case when days_2019 >= 150 and days_latest_12m >= 150 and weekday_2019 > 0
        then round((weekday_latest_12m / weekday_2019)::numeric, 4) end as recovery_ratio
from agg
