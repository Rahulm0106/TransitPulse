# Warehouse Portability: Postgres → BigQuery / Snowflake

`ingestion/load_to_warehouse.py` targets local Postgres. This documents
exactly what would need to change to point the same pipeline at BigQuery
or Snowflake instead — connection, dtype mapping, upsert strategy, and
partitioning/clustering.

## Connection

| | Postgres (current) | BigQuery | Snowflake |
|---|---|---|---|
| Client | `sqlalchemy` + `psycopg2` | `google-cloud-bigquery` (or `sqlalchemy-bigquery`) | `snowflake-connector-python` (or `snowflake-sqlalchemy`) |
| Auth | username/password | service account JSON key, or Workload Identity Federation | key-pair auth, or username/password + RBAC role |
| URL shape | `postgresql+psycopg2://user:pass@host:port/db` | `bigquery://project/dataset` | `snowflake://user:pass@account/database/schema?warehouse=X&role=Y` |
| IAM | N/A (DB-level grants) | `roles/bigquery.dataEditor` + `roles/bigquery.jobUser` on the service account | dedicated `TRANSITPULSE_LOADER` role with `USAGE`, `INSERT`, `SELECT` on the target schema |

`raw.raw_vehicle_events` (Postgres schema + table) maps to BigQuery
dataset `raw`, table `vehicle_events`, and to Snowflake schema
`RAW`, table `RAW_VEHICLE_EVENTS` (Snowflake identifiers are
case-insensitive-uppercased by default).

## Dtype mapping

| Postgres | BigQuery | Snowflake |
|---|---|---|
| `TEXT` | `STRING` | `VARCHAR` |
| `DOUBLE PRECISION` | `FLOAT64` | `FLOAT` |
| `TIMESTAMPTZ` | `TIMESTAMP` (BigQuery `TIMESTAMP` is always UTC) | `TIMESTAMP_TZ` |

Parquet's own embedded schema (`pandas.to_parquet` writes Arrow types)
survives the trip to both cloud warehouses natively, since both `bq load`
and Snowflake's `COPY INTO` read Parquet's schema directly — the mapping
above only matters for the explicit `CREATE TABLE` DDL
(`ingestion/sql/raw_vehicle_events.sql`), which each warehouse would get
its own dialect-specific version of.

## Upsert strategy — the biggest behavioral change

Postgres gets native row-level `INSERT ... ON CONFLICT (bus_id, "timestamp")
DO UPDATE`, which is what makes `load_to_warehouse.py` idempotent today.
Neither BigQuery nor Snowflake supports that exact statement, and neither
is designed for row-by-row DML at all — both charge/optimize for bulk
operations, not per-row writes. The real pattern for both:

1. **Bulk-load bronze Parquet into a staging table** (not row-by-row):
   - BigQuery: a `LoadJobConfig` pointed at the Parquet files (via
     `bq load` or the Python client), which is native, fast, and free of
     per-row DML cost.
   - Snowflake: stage the Parquet files (internal stage, or an external
     stage over the same S3 bucket bronze already lives in) and
     `COPY INTO raw.vehicle_events_staging`.
2. **`MERGE` the staging table into the target**, which both warehouses
   support natively and is the direct equivalent of Postgres's
   `ON CONFLICT DO UPDATE`:
   ```sql
   MERGE INTO raw.vehicle_events AS target
   USING raw.vehicle_events_staging AS staging
   ON target.bus_id = staging.bus_id AND target.timestamp = staging.timestamp
   WHEN MATCHED THEN UPDATE SET ...
   WHEN NOT MATCHED THEN INSERT (...) VALUES (...)
   ```
   This SQL is nearly identical across BigQuery and Snowflake (both use
   ANSI-standard `MERGE`), so `load_to_warehouse.py`'s upsert logic would
   change from "one UPSERT statement per batch of records" to "load to
   staging, then run one `MERGE` statement" — same idempotency guarantee,
   different mechanism.

## Partitioning / clustering

| | Postgres (current) | BigQuery | Snowflake |
|---|---|---|---|
| Strategy | B-tree indexes on `route_id` and `timestamp` | Time-unit **partitioning** by `DATE(timestamp)`, plus **clustering** by `route_id, bus_id` | Automatic micro-partitioning; explicit `CLUSTER BY (route_id, DATE(timestamp))` once the table is large enough to benefit |
| DDL | `CREATE INDEX ...` | `PARTITION BY DATE(timestamp) CLUSTER BY route_id, bus_id` on `CREATE TABLE` | `CLUSTER BY (route_id, DATE(timestamp))` as an `ALTER TABLE ... CLUSTER BY` |
| When it matters | Always, at any scale, since Postgres has no automatic pruning | Immediately — BigQuery bills by bytes scanned, so date partitioning directly controls query cost | Only past multi-TB scale; Snowflake's default micro-partitioning already prunes well below that, so don't add explicit clustering prematurely |

Bronze's own partitioning (`date=/route_id=` directories, from Phase 2)
lines up with this table naturally — it's the same partition keys the
warehouse table would use, just expressed as a directory layout instead
of a partitioned/clustered table.
