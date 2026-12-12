select * from {{ ref('stg_ridership_daily') }} where rides < 0
