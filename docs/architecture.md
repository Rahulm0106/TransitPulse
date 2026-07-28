# Architecture

End-to-end flow from simulated telemetry to dashboards, in the order data
actually moves through the system.

```mermaid
flowchart LR
    SIM["Simulator\n(Python, Faker)"] -->|JSONL batches| RAW["raw/\n(S3-style landing zone)"]
    RAW --> GLUE["Glue-style ingestion job\n(structural validation,\nquarantine bad rows)"]
    GLUE -->|clean| BRONZE["bronze/\n(Parquet)"]
    GLUE -->|rejected| QUAR["quarantine/\n(JSONL)"]
    BRONZE --> LOAD["load_to_warehouse.py\n(idempotent upsert)"]
    LOAD --> PG["Postgres + PostGIS\nraw.raw_vehicle_events"]
    PG --> DBT["dbt\nstaging -> intermediate -> marts"]
    DBT --> MARTS["marts.*\n(route performance,\nvehicle health, delay zones)"]
    MARTS --> GE["Great Expectations\ncheckpoint"]
    MARTS --> ML["ML layer\nIsolation Forest + delay predictor"]
    MARTS --> GRAFANA["Grafana\n(ops dashboards)"]
    MARTS --> LOOKER["Looker Studio\n(business dashboard)"]
    GE --> REPORT["Quality report\n(freshness, confidence rating)"]

    AF["Airflow\n(LocalExecutor)"] -.orchestrates.-> GLUE
    AF -.orchestrates.-> LOAD
    AF -.orchestrates.-> DBT
    AF -.orchestrates.-> GE
    AF -.orchestrates.-> REPORT
```

## Components

| Component | Role |
|---|---|
| **Simulator** (`simulator/`) | Generates a synthetic bus fleet's GPS/telemetry stream, including deliberate anomalies (impossible speed, GPS jumps, stale timestamps, sensor dropout) and structural defects, plus a ground-truth log used only for ML evaluation. |
| **Ingestion** (`ingestion/`) | An AWS Glue-style job (run as plain Pandas locally) does structural validation and quarantines malformed rows before anything reaches the warehouse; an Airflow DAG orchestrates the full pipeline. |
| **Warehouse** (`ingestion/load_to_warehouse.py`) | Idempotent upsert into Postgres/PostGIS `raw.raw_vehicle_events`; portable to BigQuery/Snowflake (see `docs/warehouse_portability.md`). |
| **Transformation** (`dbt_project/`) | staging → intermediate → marts layers, with tests wired into the DAG so a broken transformation fails the pipeline run, not just `dbt build` in isolation. |
| **Data quality** (`quality/`) | A Great Expectations checkpoint runs against the marts layer after every load; results feed the quality report and a quarantine-rate alert. |
| **Geospatial** (`geospatial/`) | Reconstructs vehicle routes from raw pings and classifies delay zones using PostGIS/GeoPandas. |
| **ML** (`ml/`) | Isolation Forest anomaly detector (unsupervised, scored against simulator ground truth) plus a bonus gradient-boosted delay predictor. |
| **Dashboards** (`dashboards/`) | Grafana ops dashboards (auto-provisioned on `docker-compose up`) for pipeline health and fleet operations; Looker Studio source queries and setup guide for a stakeholder-facing business dashboard. |

## Why this shape

- **Two validation layers, not one.** Structural checks happen at ingestion (Glue-style job); physical-plausibility and distributional checks happen after transformation (Great Expectations). This is deliberate — see `docs/case_study_data_incident.md` for a worked example of both layers catching the same underlying problem from different angles.
- **Anomalies are allowed to reach the warehouse.** The Glue-style job doesn't filter out physically-implausible-but-well-typed readings; the ML layer needs real anomalies to detect, not a pre-cleaned feed.
- **Two audiences, two dashboards.** Grafana serves engineering/ops (pipeline health, freshness, quarantine rate); Looker Studio serves business stakeholders (route delay, vehicle health) — see `docs/case_study_business_question.md` for the kind of question the latter is meant to answer.
