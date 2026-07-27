# TransitPulse

**Real-Time Mobility Analytics & Anomaly Detection Platform**

TransitPulse is an end-to-end data platform that simulates a city bus fleet's
GPS/telemetry stream and turns it into a governed analytics product: raw
events land in a bronze layer, get validated and modeled through dbt, are
checked continuously with a Great Expectations data-quality framework, and
are surfaced through both an engineering-facing Grafana ops dashboard and a
stakeholder-facing Looker Studio business dashboard. A small, honestly
evaluated ML layer flags anomalous vehicle behavior.

## Architecture

> Diagram placeholder — full Mermaid architecture diagram will be added in
> `docs/architecture.md` (Phase 10).

```
Simulator -> raw/ (S3-style landing) -> Glue-style ingestion -> bronze (Parquet)
          -> Airflow orchestration -> Postgres/BigQuery warehouse -> dbt
          -> Great Expectations -> Grafana (ops) / Looker Studio (business)
                                 -> ML anomaly detection
```

## Tech Stack

| Layer | Tech |
|---|---|
| Simulation | Python, Faker |
| Orchestration | Apache Airflow (LocalExecutor) |
| Ingestion | AWS Glue (PySpark, simulated locally with Pandas) |
| Warehouse | Postgres + PostGIS (local), portable to BigQuery/Snowflake |
| Transformation | dbt |
| Data quality | Great Expectations |
| Geospatial | GeoPandas, Shapely, PostGIS |
| ML | scikit-learn (Isolation Forest, bonus GBM delay model) |
| Ops dashboard | Grafana |
| Business dashboard | Looker Studio |
| Local infra | Docker Compose |

## Project Structure

```
transitpulse/
  simulator/     # telemetry data generator
  ingestion/      # AWS Glue job scripts + Airflow DAGs
  dbt_project/     # dbt models
  quality/          # Great Expectations suite
  geospatial/        # PostGIS/GeoPandas notebooks & scripts
  ml/                 # Isolation Forest + delay regression (bonus)
  dashboards/           # Grafana JSON configs, Looker Studio notes
  docker/                # docker-compose support files (postgres init, etc.)
  docs/                    # architecture diagram, README assets, case studies
  tests/
```

## Running Locally

Requirements: Docker Desktop, Python 3.11+.

```bash
# 1. Bring up local infra: Postgres+PostGIS, Airflow (LocalExecutor), Grafana
docker-compose up -d

# 2. Check container health
docker ps

# 3. (Python work, once later phases add code)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

> `requirements.txt` deliberately excludes `apache-airflow`: Airflow 2.x
> pins SQLAlchemy to 1.4.x, which conflicts with dbt/Great Expectations'
> SQLAlchemy 2.x requirement, so the two can't share a virtualenv. Airflow
> runs in its own container (see `docker-compose.yml`); DAG source lives in
> `ingestion/dags/` and is bind-mounted in. See the comment at the top of
> `requirements.txt` if you want the `airflow` CLI locally for DAG authoring.

Service endpoints once running:

| Service | URL | Default credentials |
|---|---|---|
| Airflow UI | http://localhost:8080 | admin / admin |
| Grafana | http://localhost:3000 | admin / admin |
| Postgres | localhost:5434 | transitpulse / transitpulse (db: `transitpulse`) |

> Postgres is mapped to host port **5434** (not the default 5432) to avoid
> colliding with a locally installed PostgreSQL service.

## Status

This project is being built in phases (see
`TransitPulse_ClaudeCode_ProjectPlan.md`). Currently complete:

- [x] Phase 0 — Repo scaffolding & environment
- [x] Phase 1 — Telemetry simulator (see `docs/simulator.md`)
- [x] Phase 2 — Ingestion layer: Glue-style validation + Airflow DAG (see `docs/aws_glue_notes.md`)
- [x] Phase 3 — Warehouse loading: idempotent upsert into `raw.raw_vehicle_events` (see `docs/warehouse_portability.md`)
- [x] Phase 4 — dbt: staging → intermediate → marts, 45 tests, real `dbt build` wired into the DAG
- [x] Phase 5 — Great Expectations checkpoint + quality report (see `docs/case_study_data_incident.md`)
- [x] Phase 6 — Geospatial delay-zone analysis (see `docs/geospatial.md`)
- [x] Phase 7 — ML: Isolation Forest anomaly detection (F1=0.723) + bonus delay predictor (see `docs/ml_evaluation.md`)
- [x] Phase 8 — Grafana ops dashboards: Pipeline Health + Fleet Operations, auto-provisioned on startup
- [ ] Phase 9 — Stakeholder dashboard: source queries + business case study done (see `docs/case_study_business_question.md`, `docs/looker_studio_setup_guide.md`); Looker Studio build itself is a manual step

## Key Results

_To be filled in as later phases land: data quality metrics, ML
precision/recall, and a sample business insight._
