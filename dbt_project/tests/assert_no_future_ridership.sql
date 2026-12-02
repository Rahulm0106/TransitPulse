select * from {{ ref('stg_ridership_daily') }} where ride_date > current_date
