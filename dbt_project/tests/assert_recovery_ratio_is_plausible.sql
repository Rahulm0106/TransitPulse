-- A route that carries more than 5x or less than 0.5% of its 2019 weekday
-- riders is far more likely a data or logic error than a real change.
select route_id, recovery_ratio
from {{ ref('fact_route_recovery') }}
where recovery_ratio is not null and (recovery_ratio > 5 or recovery_ratio < 0.005)
