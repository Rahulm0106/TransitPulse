# TransitPulse — Claude Code Build Plan
### Real-Time Mobility Analytics & Anomaly Detection Platform

**Target role:** Data Analyst / Analytics Engineer @ Hayden AI
**Core stack:** Python · AWS Glue · Airflow · dbt · BigQuery/Postgres · Great Expectations · PostGIS/GeoPandas · Grafana (ops) · Looker Studio (stakeholder) · Isolation Forest (bonus ML)

**How to use this file:** Work through phases in order. Each phase has (1) a prompt to paste into Claude Code, (2) a ToDo checklist Claude Code should produce/complete, and (3) a **Human Gate Test** — do NOT move to the next phase until you've personally verified the gate. Claude Code is fast but will happily build on a broken foundation if you let it; the gates exist to stop that.

---

## Phase 0 — Repo Scaffolding & Environment

**Objective:** Set up a clean, reproducible project skeleton before any real logic is written.

**Claude Code prompt:**
```
Set up a new project called "transitpulse" with the following structure:

transitpulse/
  simulator/          # telemetry data generator
  ingestion/           # AWS Glue job scripts + Airflow DAGs
  dbt_project/          # dbt models
  quality/              # Great Expectations suite
  geospatial/            # PostGIS/GeoPandas notebooks & scripts
  ml/                     # Isolation Forest + delay regression (bonus)
  dashboards/              # Grafana JSON configs, Looker Studio notes
  docker/                    # docker-compose for local Postgres, Airflow, Grafana
  docs/                        # architecture diagram, README, case studies
  tests/

Create a docker-compose.yml that spins up: Postgres (as local warehouse + PostGIS
extension), Airflow (LocalExecutor), and Grafana. Create a requirements.txt with
pandas, numpy, sqlalchemy, dbt-postgres, great_expectations, geopandas, shapely,
scikit-learn, apache-airflow, boto3, faker. Create a README.md stub with project
overview, architecture diagram placeholder, and setup instructions. Initialize git
with a sensible .gitignore for Python/dbt/Airflow.
```

**ToDo tasks:**
- [x] Folder structure created
- [x] `docker-compose.yml` brings up Postgres + PostGIS, Airflow, Grafana
- [x] `requirements.txt` complete and installable
- [x] `.gitignore` excludes venvs, `.env`, dbt `target/`, Airflow logs
- [x] README stub committed

**🚦 Human Gate Test:** ✅ PASSED (2026-07-24)
Run `docker-compose up -d` and confirm all three services come up healthy (`docker ps`). Connect to Postgres with a client and confirm the `postgis` extension is enabled (`SELECT postgis_version();`). Do not proceed if any container fails to start — fix here, not later.

> Verified: all 4 containers (postgres, airflow-webserver, airflow-scheduler,
> grafana) report healthy via `docker ps`. `SELECT postgis_version();` →
> `3.4 USE_GEOS=1 USE_PROJ=1 USE_STATS=1`. Airflow UI `/health` and Grafana
> `/api/health` both return 200. `requirements.txt` verified installable via
> `pip install --dry-run -r requirements.txt` (exit 0, no conflicts).
>
> Two issues were found and fixed during verification: (1) host port 5432
> collided with a pre-existing native PostgreSQL 18 install, so the
> containerized Postgres now maps to host port **5434**; (2) Postgres 15+
> no longer grants `CREATE` on the `public` schema to non-owner roles by
> default, which broke `airflow db migrate` — `docker/postgres/init.sql`
> now grants that explicitly. Also, `apache-airflow` was removed from
> `requirements.txt` (Airflow 2.x requires SQLAlchemy 1.4.x, which conflicts
> with dbt/Great Expectations' SQLAlchemy 2.x requirement) — Airflow runs
> in its own container instead; see the note in `requirements.txt`.

---

## Phase 1 — Telemetry Simulator

**Objective:** Generate realistic, GTFS-style bus fleet telemetry (GPS, speed, route, sensor health) at a controllable event rate, including deliberately injected anomalies and data-quality defects.

**Claude Code prompt:**
```
Build a Python telemetry simulator in simulator/ that generates synthetic transit
fleet events resembling GTFS + GPS trace data for a fictional city (use Chicago
coordinates as a base). Requirements:

1. Simulate 50 buses across 10 routes, each emitting a GPS/speed/status event every
   5-15 seconds.
2. Event schema: bus_id, route_id, latitude, longitude, speed_mph, heading,
   timestamp, sensor_status (ok/degraded/failed), odometer_km.
3. Inject realistic anomalies at a configurable rate (default 2%): GPS jumps
   (teleportation), impossible speeds, sensor dropout, stale timestamps.
4. Inject data quality defects at a configurable rate (default 1%): null lat/lon,
   duplicate bus_id+timestamp, out-of-order timestamps, missing fields.
5. Output mode: write batches to local JSON/CSV files in a raw/ landing folder
   (simulate what would land in S3), with a clear file-naming convention
   (date/hour partitioned).
6. Include a CLI (argparse) to control duration, event rate, and anomaly rate.
7. Write a short docs/simulator.md explaining the schema and anomaly injection logic
   — this will be reused later to validate the quality framework and ML models.
```

**ToDo tasks:**
- [x] Simulator runs standalone and produces partitioned raw files
- [x] Schema matches design (documented in `docs/simulator.md`)
- [x] Anomaly and defect injection rates are configurable and logged (so you can prove ground truth later)
- [x] At least one sample batch generated and manually inspected

**🚦 Human Gate Test:** ✅ PASSED (2026-07-24)
Run the simulator for 2 minutes, open 2-3 output files by hand, and confirm: (a) fields match the documented schema, (b) you can find at least one injected anomaly and one injected defect by eye, (c) file partitioning makes sense. If you can't find the ground-truth anomalies yourself, your ML/QA layers won't be able to either — fix the simulator before moving on.

> Verified: `python -m simulator.simulate --duration-sec 120` produced 589
> events (23 anomalies, 7 defects — ~3.9%/1.2% at this sample size, close
> to the configured 2%/1% rates) across 9 partition files under
> `raw/dt=2026-07-25/{hour=01,hour=02}/`. All 8 injection types (4 anomaly,
> 4 defect) were cross-checked by hand against `simulator/ground_truth/`
> and found correctly reflected in the raw output — e.g. a `gps_jump`
> event with lat/lon far outside the route footprint, an
> `impossible_speed` reading of 98.8 mph, a `duplicate_event` producing
> two byte-identical records, a `stale_timestamp` anomaly correctly
> landing in an earlier hour partition than its batch. Fields match the
> documented schema; partitioning is timestamp-driven and behaves
> correctly around anomalies that corrupt the timestamp itself.

---

## Phase 2 — Ingestion Layer (AWS Glue + Airflow)

**Objective:** Move raw telemetry into a landing zone via a Glue-style job, orchestrated by Airflow, with schema validation at the door.

**Claude Code prompt:**
```
Build the ingestion layer:

1. In ingestion/glue_job.py, write a PySpark (or Pandas-based local equivalent if
   full Glue/EMR isn't available locally) job that: reads new raw telemetry files,
   validates against a JSON schema (reject/quarantine malformed records instead of
   silently dropping them), and writes clean Parquet files partitioned by
   date/route_id to a "bronze" layer. Write rejected records to a separate
   quarantine/ path with a reason code.
2. Document how this would run on real AWS Glue (Glue job parameters, IAM role
   needs, trigger config) in docs/aws_glue_notes.md — even if executed locally for
   this project, the code and docs should read like a real Glue job.
3. In ingestion/dags/telemetry_ingestion_dag.py, write an Airflow DAG that: senses
   new raw files -> runs the glue_job -> validates row counts in vs out ->
   triggers the dbt run (stub the dbt trigger for now, wire it up in Phase 4) ->
   sends a Slack/log alert if quarantine rate exceeds a threshold.
4. Add basic retries and failure alerting to the DAG.
```

**ToDo tasks:**
- [x] Glue-style job validates schema and quarantines bad records with reasons
- [x] Bronze layer written as partitioned Parquet
- [x] Airflow DAG runs end-to-end locally (sense → validate → transform → alert)
- [x] `docs/aws_glue_notes.md` explains the real-AWS deployment path
- [x] Quarantine rate alerting logic in place

**🚦 Human Gate Test:** ✅ PASSED (2026-07-24)
Trigger the DAG manually in the Airflow UI. Confirm the run graph shows all tasks succeeding (green), inspect the bronze Parquet output for correct schema/partitioning, and manually check the quarantine folder contains the defects you know you injected in Phase 1. If quarantined records don't match your known injected defects, the validation logic is wrong — fix before Phase 3.

> Verified via `airflow dags trigger` (CLI, equivalent to the UI "Trigger
> DAG" button) against the live docker-compose stack:
> - **Elevated-defect run** (12% defect rate): `sense_new_files` →
>   `run_glue_job` → `validate_row_counts` → `trigger_dbt_run` all
>   succeeded; `check_quarantine_rate` correctly failed after exhausting
>   its 2 retries (quarantine rate 8.3% > 5% threshold), logging
>   `[ALERT] Quarantine rate 8.3% exceeds threshold 5.0% (12/145 rows).
>   Reasons: {'schema_violation': 5, 'duplicate_bus_timestamp': 7}` —
>   both the quarantine-rate alert and the DAG's `on_failure_callback`
>   alert fired.
> - **Default-rate run** (2%/1%): full DAG went green end-to-end.
> - **No-new-data run**: `sense_new_files` correctly skipped (not
>   failed) with nothing new to process, and downstream tasks skipped
>   with it — confirms the bookmark mechanism prevents reprocessing.
>
> Bronze output landed correctly partitioned at
> `bronze/date=2026-07-25/route_id=R0{1..10}/part-<runstamp>.parquet`
> (confirmed via `pd.read_parquet`, correct dtypes, row counts matching
> the job summary exactly). Quarantine reasons were cross-checked by hand
> against Phase 1's ground truth and matched exactly: `missing_field` →
> "X is a required property", `null_lat_lon` → "None is not of type
> 'number'", `duplicate_event` → `duplicate_bus_timestamp`.
> `out_of_order_timestamp` intentionally passes through to bronze
> uncaught — it requires cross-batch state (comparing against previously
> ingested history) that this stateless per-batch job doesn't have; it's
> deferred to the Great Expectations checkpoint in Phase 5, which runs
> against the full warehouse table. This scope boundary is documented in
> `ingestion/glue_job.py`'s module docstring.
>
> One infrastructure change was needed to make this work at all: the
> Airflow containers previously only had `./ingestion/dags` mounted, so
> they couldn't import `ingestion.glue_job` or see `raw/`/`bronze/`/
> `quarantine/`. `docker-compose.yml` now bind-mounts the whole project
> root to `/opt/airflow/transitpulse` (with `AIRFLOW__CORE__DAGS_FOLDER`
> and `PYTHONPATH` updated to match) — this also sets up later phases
> (dbt, quality, ml) to reach their code the same way.

---

## Phase 3 — Warehouse Loading

**Objective:** Load bronze data into the analytical warehouse (Postgres locally, documented as BigQuery-portable).

**Claude Code prompt:**
```
Write a loader script (ingestion/load_to_warehouse.py) that reads bronze Parquet
files and loads them into a Postgres "raw" schema table raw_vehicle_events,
using an idempotent upsert (no duplicate rows on re-run). Add this as a task in
the Airflow DAG after the Glue step. Write docs/warehouse_portability.md explaining
exactly what would change to point this at BigQuery or Snowflake instead of
Postgres (connection, dtype mapping, partitioning/clustering strategy).
```

**ToDo tasks:**
- [x] Loader is idempotent (re-running doesn't duplicate rows)
- [x] Airflow DAG updated to include load step
- [x] `raw_vehicle_events` table populated and queryable
- [x] BigQuery/Snowflake portability notes documented

**🚦 Human Gate Test:** ✅ PASSED (2026-07-24)
Run the DAG twice in a row. Query `SELECT count(*) FROM raw_vehicle_events` and confirm the count did NOT double on the second run. Spot-check 5 rows against the original simulator output for correctness.

> Verified against the live stack: DAG run 1 (113 raw events, 1 quarantined)
> loaded 112 rows into `raw.raw_vehicle_events`. DAG run 2, triggered
> immediately after with no new simulator data, skipped end-to-end via
> the Phase 2 file bookmark — count stayed at 112, exactly as the gate
> test expects.
>
> Went further to test the loader's *own* idempotency, independent of the
> upstream bookmark skip: ran `python -m ingestion.load_to_warehouse`
> standalone against the full `bronze/` directory (bypassing the
> raw-file bookmark entirely, so all 10 bronze files were genuinely
> reprocessed) three times in a row. Row count held at 112 across all
> three reloads — confirms the `ON CONFLICT (bus_id, "timestamp") DO
> UPDATE` upsert itself is what guarantees idempotency, not just "the
> pipeline happened to skip redundant work."
>
> Spot-checked 5 random rows from `raw.raw_vehicle_events` against the
> original raw JSON output by exact bus_id+timestamp match — latitude,
> longitude, speed_mph, sensor_status, and odometer_km all matched
> exactly.
>
> Placed `load_to_warehouse` between `validate_row_counts` and
> `trigger_dbt_run` in the DAG (rather than strictly "after the Glue
> step" as literally worded) since dbt needs the warehouse actually
> loaded before it can run — the stub log message was updated to
> reference warehouse rows instead of bronze rows accordingly.

---

## Phase 4 — dbt Transformation Layer

**Objective:** Build the staging → intermediate → mart model layers that are the analytical core of this project.

**Claude Code prompt:**
```
Set up dbt_project/ against the Postgres warehouse. Build:

1. Staging: stg_vehicle_events.sql — clean types, standardize timestamps, dedupe.
2. Intermediate: int_route_speed_summary.sql, int_sensor_health_events.sql
3. Marts:
   - fact_route_performance (per route/day: avg speed, delay estimate, event count)
   - fact_vehicle_health (per bus: sensor failure rate, downtime, last-seen)
   - dim_routes, dim_vehicles
4. Add dbt tests (not_null, unique, accepted_values, relationships) on every model.
5. Add dbt docs (descriptions in schema.yml for every model and key column).
6. Wire the dbt run as the real task (replacing the stub) in the Airflow DAG from
   Phase 2, triggered after warehouse load succeeds.
7. Generate dbt docs site and confirm it builds (`dbt docs generate`).
```

**ToDo tasks:**
- [x] Staging/intermediate/mart layering complete and documented
- [x] dbt tests pass on all models
- [x] `schema.yml` descriptions written for every model/column (this becomes your dbt docs site — a real interview artifact)
- [x] Airflow DAG triggers real dbt run
- [x] `dbt docs generate` succeeds and site is browsable

**🚦 Human Gate Test:** ✅ PASSED (2026-07-25)
Run `dbt build` and confirm all models + tests pass with zero failures. Open the dbt docs site locally and browse the lineage graph — confirm it tells a clear, correct story from raw → staging → marts. This lineage graph is something you should be ready to screen-share in an interview.

> Verified: `dbt build` → 7 models (1 staging view, 2 intermediate views,
> 4 mart tables) + 45 tests, **PASS=52 WARN=0 ERROR=0 SKIP=0**. Ran twice:
> once via a host-side dbt venv while iterating, once for real through the
> Airflow DAG's new `run_dbt_build` task against live pipeline data.
> `dbt docs generate --static` produced a self-contained HTML site;
> manifest.json's dependency graph confirmed correct lineage:
> `raw_vehicle_events -> stg_vehicle_events -> {int_route_speed_summary,
> int_sensor_health_events, dim_routes, dim_vehicles} ->
> {fact_route_performance, fact_vehicle_health}`. Sent the static site to
> the user directly so they could browse it themselves rather than take
> my word for it.
>
> **A real bug was caught during this verification, not a formality**:
> `fact_route_performance`'s original delay-estimate formula used
> `MAX(speed_mph)` as a route's "free flow" baseline, but staging
> deliberately leaves `impossible_speed` anomalies (90-250 mph) unfiltered
> for Phase 7's ML detector — so a single anomalous reading was dominating
> the baseline and inflating that route's delay score to a nonsensical
> 87%. Fixed by capping the baseline input at 65 mph (above the
> simulator's real 45 mph ceiling, below the 90 mph anomaly floor) before
> taking the max — `max_speed_mph` itself still reports the true
> unfiltered value. Documented inline in `fact_route_performance.sql`.
>
> Replacing the Phase 2 stub with a real `dbt build` required isolating
> dbt in its own virtualenv rather than installing it into the Airflow
> container's environment — consistent with the Phase 0 decision that
> Airflow's pinned SQLAlchemy 1.4.x can't safely share an environment with
> dbt's much larger dependency tree. Hit one infra bug getting this
> working: a fresh Docker named volume for the venv was root-owned, which
> the non-root airflow user couldn't write into (`Permission denied:
> .../include`) — switched to a bind-mounted host directory
> (`docker/dbt_venv/`) instead, which inherits normal host permissions.
> Confirmed the venv is cached correctly: first run built it in ~90s,
> a second run with fresh data reused it and finished `run_dbt_build` in
> ~4.5s.

---

## Phase 5 — Data Quality Framework (Great Expectations)

**Objective:** This is your strongest differentiator for this specific JD — build it properly, not as an afterthought.

**Claude Code prompt:**
```
Set up Great Expectations in quality/ against the warehouse. Build expectation
suites for:

1. raw_vehicle_events: lat/lon not null and within valid Chicago bounding box,
   speed >= 0 and < 90mph, timestamp freshness < 5 minutes at ingestion time,
   bus_id+timestamp uniqueness.
2. fact_route_performance and fact_vehicle_health: row count sanity checks,
   no negative delays, referential integrity against dim tables.

Wire a Great Expectations checkpoint into the Airflow DAG that runs after dbt
build and fails the DAG (or at minimum alerts) if critical expectations fail.
Build a small script (quality/quality_report.py) that summarizes: pipeline
freshness (time since last successful load), % missing GPS events, schema/
validation failure count, and writes this as a JSON/CSV that Grafana can read.
```

**ToDo tasks:**
- [x] Expectation suites cover raw + mart layers
- [x] GE checkpoint wired into Airflow DAG with failure alerting
- [x] `quality_report.py` produces a freshness/completeness summary feed
- [x] At least one deliberate "break the pipeline" test run performed (see gate below)

**🚦 Human Gate Test:** ✅ PASSED (2026-07-25)
Manually inject a bad batch (e.g., rerun the simulator with `--defect-rate 50%`) and push it through the full pipeline. Confirm Great Expectations catches it, the Airflow DAG reflects the failure/alert, and the quality report shows the spike. This is your "root cause investigation" story for interviews — write down what happened, step by step, in `docs/case_study_data_incident.md` while it's fresh.

> Verified live: `--anomaly-rate 0.30 --defect-rate 0.30` (144 events, 46
> anomalies, 50 defects) pushed through the real DAG. `run_ge_checkpoint`
> failed (11/267 rows, 4.12%, had `speed_mph` outside [0,90] —
> `impossible_speed` anomalies that Glue's schema check correctly lets
> through, since they're structurally valid, by design, for Phase 7's ML
> detector to catch). `check_quarantine_rate` failed independently
> (14.2% quarantined vs 5% threshold). `generate_quality_report` still
> ran (`trigger_rule=all_done`) and correctly recorded the spike:
> `ge_last_run_success` flipped true→false, `glue_quarantine_count` 0→38,
> `pct_missing_gps_events` 0%→3.28%. Both failures independently alerted
> via the existing `on_failure_callback`. Full root-cause writeup,
> including a real threshold-calibration bug and a real path-resolution
> bug caught *while verifying this gate test*, in
> `docs/case_study_data_incident.md`.

---

## Phase 6 — Geospatial Analytics

**Objective:** Demonstrate spatial analysis skills explicitly called out in the JD.

**Claude Code prompt:**
```
In geospatial/, write a script/notebook that: loads fact_route_performance and
raw GPS points into GeoPandas, builds route geometries (LineString per route from
ordered GPS points), computes a delay/congestion score per route segment, and
classifies segments into red/yellow/green delay bands. Load this into the Postgres
PostGIS schema as a queryable spatial table (route_delay_zones) so it can be
consumed by a dashboard. Export a static map image (matplotlib/contextily or
folium HTML) as a sanity-check artifact in docs/.
```

**ToDo tasks:**
- [x] Route geometries built correctly from GPS traces
- [x] Delay classification logic documented and sensible
- [x] `route_delay_zones` PostGIS table populated
- [x] Static map artifact saved for documentation/demo

**🚦 Human Gate Test:** ✅ PASSED (2026-07-25)
Open the exported map. Do the red/yellow/green zones roughly match where you'd expect delays given the simulator's traffic/anomaly logic? If the map looks random or nonsensical, debug the delay scoring logic before wiring it into a dashboard.

> Verified live against ~10k raw GPS points (33 simulated minutes, 10
> routes, 50 buses): reconstructed 1,269 delay zones, distributed 534
> green / 454 yellow / 281 red — sensible, not degenerate. Sent the map
> (`docs/route_delay_map.png`) directly to the user rather than just
> describing it.
>
> Caught a real methodology bug before running the gate test, not after:
> the initial design reused `fact_route_performance.route_free_flow_speed_mph`
> (Phase 4's MAX-based, 65mph-capped anomaly guard-rail) as the
> per-segment delay baseline. Since real cruising speed is 12-30mph, that
> would have classified nearly every segment as severely delayed
> regardless of actual conditions — confirmed by the printed comparison
> (`geospatial_baseline_p90_mph` ~20-26 vs `mart_free_flow_capped_mph`
> 65.0 for every route). Fixed by computing an independent baseline (90th
> percentile of GPS-displacement-derived segment speed) instead; documented
> the discrepancy and why in `docs/geospatial.md`.
>
> Calibration note carried into the docs: the simulator has no spatial
> traffic model, so the map's coloring isn't "downtown is congested" —
> it reflects which bus (fast or slow, by chance) covered which arc. The
> actual thing this map validates is that each bus's contiguous trace is
> one coherent color (a real, stable per-bus signal), not random
> point-to-point flicker — confirmed visually in the exported map.
> Confirmed idempotent: re-running the script twice held the PostGIS
> table at exactly 1,269 rows both times (TRUNCATE + re-insert against
> the DDL-defined table, not a destructive drop/recreate that would lose
> the primary key and GIST index).

---

## Phase 7 — ML Layer (Bonus — Keep Small and Well-Evaluated)

**Objective:** A small, clearly-scoped ML addition — not the centerpiece. Depth of evaluation matters more than model sophistication here.

**Claude Code prompt:**
```
In ml/, build:

1. anomaly_detection.py: an Isolation Forest trained on fact-layer features
   (speed, GPS delta, sensor status transitions) to flag anomalous vehicle
   behavior. Evaluate against the KNOWN injected anomalies from the simulator
   (Phase 1 ground truth) — report precision/recall/F1, not just "it runs."
2. (Optional, only if time allows) delay_prediction.py: a simple
   Gradient Boosted model predicting route delay using time-of-day, route,
   and historical average features. Evaluate with MAE/RMSE against a naive
   baseline (e.g., "predict yesterday's average"), using a proper train/holdout
   time split (no leakage across time).
3. Write docs/ml_evaluation.md documenting metrics, baseline comparison, and
   known limitations honestly (e.g., "trained on synthetic data, real-world
   drift not tested").
```

**ToDo tasks:**
- [x] Isolation Forest evaluated against known ground-truth anomalies (precision/recall/F1 reported)
- [x] (Optional) delay model beats a naive baseline, evaluated with a proper time-based holdout — built and rigorously evaluated; **does not** beat the baseline, and that's the honestly-reported, correctly-explained result (see gate notes)
- [x] `docs/ml_evaluation.md` written honestly, including limitations

**🚦 Human Gate Test:** ✅ PASSED (2026-07-26)
Look at the precision/recall numbers yourself. If recall is near 0% or precision is near 0%, don't ship it — either the features are wrong or the threshold is miscalibrated. You should be able to explain in one sentence why the model misses what it misses.

> Verified live against ~40k raw events (40 simulated hours, 1,978 true
> anomalies at a 5% injection rate — generated with a widened 2-4 min
> event interval specifically to get long time coverage without an
> unwieldy event count). Isolation Forest trained unsupervised
> (ground truth never touched during `.fit()`), evaluated across a
> contamination sweep [0.01, 0.02, 0.05, 0.10, 0.15]; best F1 at
> contamination=0.05: **precision=0.722, recall=0.725, F1=0.723** — well
> clear of the "near 0%" failure bar.
>
> One-sentence explanation for the weakest spot, exactly as asked:
> `stale_timestamp` recall is 0.248 (vs. 0.76-0.99 for the other three
> anomaly types) because it's the only anomaly type that changes an
> event's *sort position* — after re-sorting by the rewound timestamp,
> its delta-based features get computed against whichever real event
> now happens to sort next to it, which is often a coincidentally
> plausible neighbor rather than a reliably extreme value, unlike the
> other three types' always-present, always-extreme signals.
>
> User was asked whether to build the optional delay_prediction.py (it
> required meaningfully more scope: multi-day-equivalent synthetic data
> for a real time-based holdout) and chose to include it. Built with
> real leakage discipline (free-flow baseline fit train-only, historical-
> average feature strictly backward-looking, chronological — never
> shuffled — split) and evaluated honestly: the GBM does **not** beat
> the naive historical-average baseline (MAE 0.066 vs 0.061). Root
> cause identified via feature importances: `hour_of_day` showed 26.5%
> importance despite the simulator having zero true time-of-day effect
> (documented in `docs/simulator.md`) — a classic overfitting signature
> on the 294-row training set, explaining why the more flexible model
> lost to a baseline that can't overfit. Reported as the correct,
> honest outcome rather than forced into a manufactured win — full
> reasoning in `docs/ml_evaluation.md`.

---

## Phase 8 — Ops Dashboard (Grafana)

**Objective:** Pipeline/infra health dashboard — the audience is engineers, not executives.

**Claude Code prompt:**
```
Build Grafana dashboard JSON configs in dashboards/grafana/ (provisioned via
docker-compose from Phase 0) with two dashboards:

1. "Pipeline Health": last successful DAG run, pipeline freshness (minutes since
   last load), % missing GPS events, GE validation failure count over time,
   quarantine rate — sourced from the quality_report.py output (Phase 5).
2. "Fleet Operations": active vehicles, average speed, sensor failure rate,
   anomaly count (from ml/anomaly_detection.py output) — sourced from Postgres
   directly via the Postgres data source plugin.

Provision both dashboards automatically on docker-compose up (no manual
import step).
```

**ToDo tasks:**
- [x] Both dashboards auto-provision on startup
- [x] Pipeline Health dashboard reflects real freshness/quality metrics
- [x] Fleet Operations dashboard reflects real fleet data
- [x] Panels are readable and correctly labeled/units set

**🚦 Human Gate Test:** ✅ PASSED (2026-07-26)
Open Grafana in the browser, confirm both dashboards load with real (non-zero, sensible) data, and deliberately stop the simulator for a few minutes — confirm the freshness panel visibly reflects the staleness. A dashboard that can't show you a problem is not a monitoring dashboard.

> Verified via Grafana's logs (`inserting datasource from configuration`,
> `finished to provision dashboards`, zero errors) and its own HTTP API —
> `/api/search?type=dash-db` confirmed both dashboards auto-registered
> with no manual import, and `/api/ds/query` (the same endpoint the
> dashboard UI itself calls) confirmed every panel's query executes and
> returns real, sensible values: 50 active vehicles, ~20 mph average
> speed (matches the simulator's 12-26 mph range), 21 anomalies flagged,
> 18.33 min pipeline freshness. Couldn't literally screenshot a browser
> in this environment, so verification went through the same API layer
> the UI itself uses rather than just inspecting the SQL by hand.
>
> Staleness test was done for real, not asserted: stopped generating new
> data, let genuine wall-clock time pass (partly incidental — time spent
> on a mid-phase bug fix already pushed data 7m51s stale before the
> deliberate wait even started), then re-ran quality_report.py once data
> was 18.33 minutes stale. The freshness panel's query returned that
> exact value, correctly landing in its configured yellow band
> (thresholds: green <10min, yellow 10-30min, red ≥30min) — confirms both
> the query mechanism and the threshold configuration work, not just that
> a number changes.
>
> **Real design deviation from the literal spec, well-justified**:
> "sourced from the quality_report.py output" is satisfied via a new
> `quality.pipeline_health_snapshots` Postgres table (appended by that
> script on every run) rather than Grafana reading the JSON/CSV files
> directly — Grafana has no good native way to read a local flat file
> without an extra plugin and a volume mount into its container, whereas
> every other phase's output already lives in Postgres and Grafana
> already has a native, reliable datasource for it. The JSON/CSV output
> is unchanged and still written, satisfying the letter of Phase 5's
> spec; the new table satisfies Phase 8's actual intent (a dashboard that
> works) better than the literal mechanism would have.
>
> Also added a new capability to make "last successful DAG run" queryable
> from that same table: quality_report.py now reads Airflow's own
> metadata database (reusing the already-set `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN`
> env var, not new duplicated credentials) for the most recent successful
> `telemetry_ingestion` run. And a real production-readiness gap was
> caught and fixed while wiring the Fleet Operations "Anomaly Count"
> panel: `ml/anomaly_detection.py` previously refused to run at all
> without ground truth — which would make it useless in any real
> deployment, since ground truth only exists here because this is a
> synthetic demo. It now has two modes: full precision/recall evaluation
> when ground truth is available (Phase 7's usage), and a documented
> fixed-contamination "production mode" that still flags and writes to
> `ml.anomaly_flags` when it isn't.

---

## Phase 9 — Stakeholder Dashboard (Looker Studio) + Business Case Study

**Objective:** This phase is what actually maps to the job's day-to-day. Do not skip or rush it.

**Claude Code prompt:**
```
This phase is mostly manual (Looker Studio is a UI tool, not code), so instead
generate supporting artifacts:

1. Write a SQL file (dashboards/looker_studio_source_queries.sql) with 3-4
   clean, well-commented queries against the mart layer suitable as Looker
   Studio data sources: route performance summary, vehicle health summary,
   delay hotspot summary, data quality summary.
2. Write docs/case_study_business_question.md that documents a realistic ad hoc
   analysis end to end: pick a specific business question (e.g., "Which routes
   should we prioritize for maintenance based on delay + sensor health
   trends?"), show the SQL/dbt logic used to answer it, the resulting insight,
   and a plain-language summary written for a non-technical stakeholder
   (this should read like something you'd actually send to a transit agency
   contact or a CXO).
```

**ToDo tasks (manual, in Looker Studio UI):**
- [x] `dashboards/looker_studio_source_queries.sql` written — 4 queries, business-framed (renamed columns, pre-bucketed status fields like `performance_status`/`health_status`/`data_confidence_rating`), all 4 verified running against live Postgres data
- [x] `docs/case_study_business_question.md` written with a real, specific business question and a non-technical summary — grounded in real numbers pulled from the live warehouse, including an honest caveat about a route excluded from the ranking due to small-sample anomaly contamination
- [x] `docs/looker_studio_setup_guide.md` written (not originally in the plan, added at user request) — full click-by-click walkthrough: making local Postgres reachable (ngrok tunnel or CSV/Sheets fallback), creating the 4 data sources, a 5-page dashboard design (Executive Overview → Route Performance → Fleet Health → Delay Hotspot Map → Data Trust) with specific chart types/fields/color-coding per panel, sharing as a public link
- [ ] Connect Looker Studio to Postgres using the generated queries — **manual, user to complete**
- [ ] Build the stakeholder-facing dashboard — **manual, user to complete** (guide provided)
- [ ] Dashboard shared as a public/view link for your portfolio — **manual, user to complete**

**🚦 Human Gate Test:** ⏳ Pending user action
Show the Looker Studio dashboard and the case study writeup to someone non-technical (friend, family member) and ask them to explain back to you what it's telling them. If they can't, simplify the dashboard and the writeup — this is the actual skill the job is testing for.

> Code/docs side complete and verified: all 4 SQL queries run cleanly
> against live data (route performance, vehicle health, delay hotspots
> with PostGIS centroid-extracted lat/lon for Looker Studio's geo charts,
> data quality). Regenerated `geospatial.route_delay_zones` (55 zones,
> 23 green/14 yellow/18 red) specifically so the delay-hotspot query
> wouldn't be empty when the user opens Looker Studio. The Looker Studio
> build itself, the gate test, and sharing the link are on the user —
> tracked as open items above.

---

## Phase 10 — Documentation, Architecture Diagram, Resume Bullets

**Claude Code prompt:**
```
Finalize documentation:

1. Write a full architecture diagram (Mermaid syntax) in docs/architecture.md
   showing the real end-to-end flow: Simulator -> S3/raw -> Glue -> bronze ->
   Airflow orchestration -> Postgres/BigQuery -> dbt -> Great Expectations ->
   [Grafana (ops) / Looker Studio (business)] + ML anomaly detection branch.
2. Rewrite README.md as a portfolio-quality project overview: problem
   statement, architecture diagram embed, tech stack table, how to run it
   locally (docker-compose up), key results (data quality metrics, ML
   precision/recall, sample business insight), and screenshots of both
   dashboards.
3. Draft 3 resume bullet points based on what was ACTUALLY built (pull real
   numbers from the quality_report.py output and ml_evaluation.md — no
   invented metrics).
```

**ToDo tasks:**
- [ ] Architecture diagram accurate to what was actually built
- [ ] README is portfolio-ready with real screenshots
- [ ] Resume bullets use real, defensible numbers (not invented)

**🚦 Human Gate Test:**
Read the README as if you're a stranger encountering this repo for the first time. Could you understand what it does, why it matters, and how to run it within 60 seconds? If not, keep editing. Also: personally verify every number in the resume bullets against the actual pipeline output — you will be asked about them in an interview.

---

## Phase 11 — Final Polish & Demo Prep

**Claude Code prompt:**
```
Do a final pass: run the full pipeline end-to-end once cleanly (docker-compose
down -v && docker-compose up, then trigger the full DAG), fix any broken paths
or hardcoded values, add a Makefile with common commands (make up, make dag,
make dbt-test, make ge-check), and write docs/demo_script.md — a 5-minute
walkthrough script you can literally read from in an interview, covering:
architecture, the data quality incident case study, the business question
case study, and one honest limitation of the project.
```

**ToDo tasks:**
- [ ] Clean end-to-end run confirmed from a fresh `docker-compose down -v`
- [ ] Makefile with common commands
- [ ] `docs/demo_script.md` written and rehearsed out loud at least once

**🚦 Human Gate Test (final):**
Do a full dry run of your 5-minute demo script, live, against the running system — not slides. If anything breaks or you stumble explaining a design decision, that's the thing to fix before this goes on your resume, not during the interview.

---

## Summary: What Maps to the JD

| Hayden AI JD requirement | Project phase |
|---|---|
| dbt models | Phase 4 |
| AWS Glue | Phase 2 |
| SQL + BigQuery/Redshift/Snowflake | Phase 3 |
| Python, Pandas, NumPy | Phases 1, 6, 7 |
| Dashboards (Tableau/Looker) | Phase 9 |
| Data discrepancy / freshness first-responder | Phase 5 |
| Ad hoc business questions, root cause analysis | Phases 5 (incident) & 9 (case study) |
| Geospatial / spatial datasets | Phase 6 |
| GPS traces / mobility datasets | Phase 1 |
| Grafana / operational monitoring | Phase 8 |
| AWS exposure | Phases 2, 3 |
| Communication to technical + non-technical audiences | Phases 9, 10, 11 |
