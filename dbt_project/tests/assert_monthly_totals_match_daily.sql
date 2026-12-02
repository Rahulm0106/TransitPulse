-- The monthly mart must add up to exactly the same total as the daily data.
select d.total as daily_total, m.total as monthly_total
from (select sum(rides) as total from {{ ref('stg_ridership_daily') }}) d
cross join (select sum(total_rides) as total from {{ ref('fact_ridership_monthly') }}) m
where d.total <> m.total
