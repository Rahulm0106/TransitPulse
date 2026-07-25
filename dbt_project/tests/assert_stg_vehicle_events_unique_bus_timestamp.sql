-- Singular test: fails if any (bus_id, event_timestamp) pair appears more
-- than once. dbt's built-in `unique` test only covers single columns, and
-- this project intentionally skips adding dbt_utils (a real dependency
-- most production dbt projects would add for
-- `dbt_utils.unique_combination_of_columns`) to keep this demo runnable
-- without a `dbt deps` step — this is the equivalent check written by hand.

select
    bus_id,
    event_timestamp,
    count(*) as row_count
from {{ ref('stg_vehicle_events') }}
group by 1, 2
having count(*) > 1
