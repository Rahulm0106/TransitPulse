-- Cleans types, standardizes the timestamp column name/type, and dedupes
-- defensively on (bus_id, timestamp). The warehouse's primary key already
-- enforces this uniqueness on load (see ingestion/load_to_warehouse.py),
-- but staging shouldn't assume that invariant holds forever — a future
-- loader change or manual data load could violate it, and this model
-- should still produce a clean one-row-per-event result if it did.

with source as (

    select * from {{ source('raw', 'raw_vehicle_events') }}

),

deduped as (

    select
        *,
        row_number() over (
            partition by bus_id, "timestamp"
            order by loaded_at desc
        ) as _row_num
    from source

),

renamed as (

    select
        bus_id,
        route_id,
        latitude::double precision as latitude,
        longitude::double precision as longitude,
        speed_mph::double precision as speed_mph,
        heading::double precision as heading,
        "timestamp"::timestamptz as event_timestamp,
        sensor_status,
        odometer_km::double precision as odometer_km,
        source_file,
        loaded_at
    from deduped
    where _row_num = 1

)

select * from renamed
