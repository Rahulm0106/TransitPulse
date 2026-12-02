# TransitPulse

**Real-Time Mobility Analytics & Anomaly Detection Platform**

TransitPulse is an end-to-end data platform that simulates a city bus fleet's
GPS/telemetry stream and turns it into a governed analytics product: raw
events land in a bronze layer, get validated and modeled through dbt, are
checked continuously with a Great Expectations data-quality framework, and
are surfaced through both an engineering-facing Grafana ops dashboard and a
stakeholder-facing Looker Studio business dashboard. A small, honestly
evaluated ML layer flags anomalous vehicle behavior.

**[Watch the project walkthrough video](https://youtu.be/X-sdYQ67tuA)**

## Architecture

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

Component-by-component breakdown and design rationale: [`docs/architecture.md`](docs/architecture.md).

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

## Web app

A public site built on top of the pipeline results: live map replay of the fleet,
route performance, vehicle sensor health, an anomaly explorer, data-quality
status and an architecture page. It reads small static files, so it needs no
database.

```bash
# 1. run the pipeline (see below), then export a snapshot
python -m export.export_snapshot --out web/public/data

# 2. run the site
cd web && npm install && npm run dev      # http://localhost:3000
```

The snapshot is about 3 MB of JSON. All data is synthetic.

## Tests

```bash
pip install pytest
python -m pytest        # simulator, ingestion validation and export helpers; no database needed
```

## Running Locally

Requirements: Docker Desktop, Python 3.11+.

```bash
# 1. Copy the env template and adjust if needed (defaults work out of the box)
cp .env.example .env

# 2. Bring up local infra: Postgres+PostGIS, Airflow (LocalExecutor), Grafana
docker-compose up -d

# 3. Check container health
docker ps

# 4. Python environment, for running the simulator/ingestion/dbt/ML scripts directly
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

## Key Results

Numbers from real runs against the simulator — see the linked docs for full
methodology, honest caveats, and how to reproduce them.

- **Data quality catches real problems.** In a stress test with anomaly/defect
  rates turned up to 30% (10x normal), two independent layers flagged the
  same underlying issue from different angles: the ingestion-layer quarantine
  rate hit 14.2% (past the 5% alert threshold) and the Great Expectations
  checkpoint caught `speed_mph` out of physical range in 4.12% of loaded rows.
  See [`docs/case_study_data_incident.md`](docs/case_study_data_incident.md).
- **Isolation Forest anomaly detector: precision=0.722, recall=0.725,
  F1=0.723** on ~40k events, tuned via a real contamination sweep rather than
  a guess. Recall varies sharply by anomaly type (0.99 for sensor dropout,
  down to 0.25 for stale timestamps) — see
  [`docs/ml_evaluation.md`](docs/ml_evaluation.md) for why.
- **The bonus delay predictor honestly loses to its baseline** (GBM MAE
  0.0649 vs. naive historical-average MAE 0.0619) — reported as-is rather than
  massaged into a win, with the overfitting cause diagnosed in
  [`docs/ml_evaluation.md`](docs/ml_evaluation.md).
- **Business-facing case study:** on the small July 2026 sample, route R04 showed
  a 61.7% delay score (flagged for a data-volume caveat), with R03 (42.8%) and
  R01 (41.7%) as the next priorities. On the larger 40K-event run behind the web
  app, routes are nearly identical (2.1–3.0% below their own typical speed)
  because the simulator has no rush-hour pattern. The case study keeps its
  original sample and is a worked example of the method. See
  [`docs/case_study_business_question.md`](docs/case_study_business_question.md).

**Live stakeholder dashboard (Looker Studio):**
[View the TransitPulse dashboard](https://datastudio.google.com/reporting/d814ba1e-2f52-4040-a8bb-89980d1e5c1b)

## License

[MIT](LICENSE)
