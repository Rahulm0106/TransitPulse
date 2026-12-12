-- One row per route per day of real CTA ridership. Types are fixed and
-- daytype is expanded to a readable label. The raw table's primary key already
-- guarantees uniqueness; the tests in _stg__models.yml keep checking it.

select
    route as route_id,
    ride_date,
    daytype,
    case daytype
        when 'W' then 'weekday'
        when 'A' then 'saturday'
        when 'U' then 'sunday_holiday'
    end as day_type,
    rides::integer as rides,
    loaded_at
from {{ source('raw', 'raw_ridership_daily') }}
