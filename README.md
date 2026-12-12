# TransitPulse

**Real-Time Mobility Analytics & Anomaly Detection Platform**

TransitPulse is an end-to-end data platform that simulates a city bus fleet's
GPS/telemetry stream and turns it into a governed analytics product: raw
events land in a bronze layer, get validated and modeled through dbt, are
checked continuously with a Great Expectations data-quality framework, and
are surfaced through both an engineering-facing Grafana ops dashboard and a
stakeholder-facing Looker Studio business dashboard. A small, honestly
evaluated ML layer flags anomalous vehicle behavior.

**[Open the live app](https://transit-pulse-eta.vercel.app)** · **[Watch the project walkthrough video](https://youtu.be/X-sdYQ67tuA)**

![Service briefing: real CTA ridership recovery next to simulated fleet metrics](docs/img/briefing.png)

It is built for the people who run a bus network: service planners deciding where
to cut or add trips, controllers watching for slow stretches, maintenance teams
chasing unreliable sensors, and data leads who need to trust the numbers. Real
CTA ridership, route numbers and route lines sit beside a simulated fleet, so every
check, flag and rejected record can be shown working end to end.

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
  export/         # warehouse -> static snapshot for the web app, plus the real-route step
  web/             # Next.js site (reads the snapshot; no database)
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

## Real data: CTA bus ridership

Besides the simulated fleet, the pipeline ingests **1.1M rows of real CTA bus ridership**
(daily boardings per route, 2001 to 2026) from the City of Chicago open data portal.

```bash
python -m ingestion.ridership           # download, validate, quarantine, load (about 5 minutes)
cd dbt_project && dbt build --profiles-dir .
python -m export.export_snapshot --out web/public/data
```

- Pages are fetched with retries, each row is validated (dates, day types, no negative rides) and rejects are quarantined.
- Loading is an idempotent upsert on route and date.
- dbt builds monthly, yearly and per-route recovery tables. Tests include a reconciliation that monthly totals equal the daily data.
- Findings (see the Ridership page): 2025 ridership is about 84% of 2019. Like for like across the 122 routes that ran in both periods, weekdays are at 82% of 2019, Saturdays at 96% and Sundays at 102%.
- The raw dataset is not committed. Data provided by the Chicago Transit Authority; this project is not affiliated with or endorsed by CTA.

## Web app

A public site built on the pipeline results. It is organised by job:

| Section | For | Shows |
|---|---|---|
| Today's briefing | everyone | headline finding and a route scorecard that joins real ridership recovery with simulated fleet metrics |
| Ridership recovery, Routes & fleet | planners, maintenance | real CTA recovery by route and day type; speed, slowdown and sensor health by route |
| Live map | controllers | 50 simulated buses replayed on real CTA routes; slow stretches and flagged events appear as they happen |
| Anomalies, Data quality, How it works | data leads | detector accuracy and its misses, rejected records, every automated check, the architecture |

![Live map: simulated buses on real CTA routes](docs/img/live-map.jpg)

### What is real and what is simulated

| Real (City of Chicago open data) | Simulated |
|---|---|
| Ridership by route and day, 2001 to 2026 | Bus positions, speeds and sensor readings |
| Route numbers, street names and route lines | Anomalies and the faults injected to test the detector |

The simulator drives buses around ten generated loops. At export time each loop is paired
with a real CTA route (the nine busiest by 2019 weekday riders, plus route 3 King Drive),
and a bus that is a given fraction of the way round its loop is drawn the same fraction of
the way along the real route. Every simulated number is unchanged; only the drawing moves.
The code is in [`export/real_routes.py`](export/real_routes.py). Vehicle numbers stay
simulated because agencies do not publish bus sensor data.

```bash
# 1. run the pipeline (see below), then export a snapshot (also places buses on real routes)
python -m export.export_snapshot --out web/public/data

# 2. run the site
cd web && npm install && npm run dev      # http://localhost:3000
```

The snapshot is about 3 MB of JSON, so the site needs no database. Mobile and accessibility
results are in [`docs/lighthouse.md`](docs/lighthouse.md). A [presales kit](docs/presales/README.md)
(discovery questions, demo script, pitch, objections, ROI sketch) shows how to introduce it to a transit agency.

<img src="docs/img/mobile-briefing.jpg" alt="Mobile view of the service briefing" width="240">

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
