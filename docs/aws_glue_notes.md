# From Local to Real AWS Glue

`ingestion/glue_job.py` is a local Pandas equivalent of what would run as
an AWS Glue job in production. This doc maps every piece of the local
setup onto its real-AWS counterpart, so the code and this document
together read like an actual deployment plan, not just a local script.

## Job type: Python Shell, not PySpark ETL

At this data volume (tens of thousands of events/day for a 50-bus fleet),
a full Glue Spark ETL job is overkill — you'd pay for Spark cluster
startup (~1 min DPU warm-up) to process a few thousand rows. The right
fit is a **Glue Python Shell job** (1 DPU, boots in seconds, runs plain
Python with pandas/pyarrow/jsonschema as `--additional-python-modules`).
`process_batch()` in `glue_job.py` would run essentially unchanged as a
Python Shell job's entrypoint — the only real difference is reading from
and writing to `s3://` paths via `boto3`/`s3fs` instead of local disk.

Graduate to a real **Glue ETL (PySpark) job** once volume grows enough
that single-threaded pandas can't keep up within the job's timeout, or
once you need Spark-native features like DynamicFrame schema evolution
tracking across many source tables.

## Job parameters

```
--JOB_NAME                     transitpulse-telemetry-ingestion
--raw_bucket                   s3://transitpulse-raw/
--raw_prefix                   telemetry/
--bronze_bucket                s3://transitpulse-bronze/
--bronze_prefix                vehicle_events/
--quarantine_bucket             s3://transitpulse-quarantine/
--quarantine_prefix            vehicle_events/
--job-bookmark-option          job-bookmark-enable
--additional-python-modules    pandas>=2.1,pyarrow>=14,jsonschema>=4.20
--TempDir                      s3://transitpulse-glue-temp/
--enable-metrics                true
--enable-continuous-cloudwatch-log  true
```

`--job-bookmark-option job-bookmark-enable` is the direct real-AWS
counterpart of `ingestion/state.py`'s local bookmark file: Glue tracks
which S3 objects it has already processed (by path + last-modified/ETag)
so re-running the job only picks up new files, without needing to manage
that state yourself.

## IAM role

A dedicated `transitpulse-glue-role` (Glue's job execution role), trusted
by `glue.amazonaws.com`, with:

- **AWS-managed baseline**: `AWSGlueServiceRole` (CloudWatch Logs, Glue
  Data Catalog access, S3 access to the default Glue temp/script buckets).
- **Custom inline policy**, scoped to this project's buckets only:
  - `s3:GetObject`, `s3:ListBucket` on `transitpulse-raw/*`
  - `s3:PutObject`, `s3:GetObject`, `s3:ListBucket` on
    `transitpulse-bronze/*` and `transitpulse-quarantine/*`
  - `s3:GetObject`, `s3:PutObject` on `transitpulse-glue-temp/*`
  - `kms:Decrypt`, `kms:GenerateDataKey` if the buckets use a customer-
    managed KMS key
  - `glue:GetTable`, `glue:UpdateTable`, `glue:CreateTable` on the
    `transitpulse` Glue Data Catalog database, if the job registers the
    bronze schema (see below)
- No write access to `raw/` (ingestion should never mutate source data)
  and no access to any bucket outside this project.

## Trigger config

Two realistic options, both landing in the same place:

1. **EventBridge S3 trigger**: an S3 "Object Created" event on
   `transitpulse-raw/telemetry/*` (via EventBridge notifications enabled
   on the bucket) fires an EventBridge rule that starts the Glue job
   directly, or starts a Glue Workflow if you want built-in job-chaining
   instead of Airflow.
2. **Airflow-orchestrated (what this project actually models)**: in
   production this DAG would run on **Amazon MWAA** (Managed Workflows
   for Apache Airflow), using the `amazon` provider's `GlueJobOperator`
   in place of the local `run_glue_job` task, and either an
   `S3KeySensor`/`S3PrefixSensor` or a scheduled interval in place of the
   local `sense_new_files` task. Everything else in
   `telemetry_ingestion_dag.py` — the row-count validation, the stub dbt
   trigger, the quarantine-rate alert — carries over unchanged, since none
   of that logic is AWS-specific.

## Schema / Data Catalog

Register the bronze output as a Glue Data Catalog table
(`transitpulse.vehicle_events`), partitioned by `date` and `route_id` —
either via a Glue Crawler pointed at `s3://transitpulse-bronze/vehicle_events/`
on a schedule, or by having the job call `glue:CreateTable`/`BatchCreatePartition`
directly after each write (faster and avoids crawler drift, at the cost of
the job owning the schema). This is what makes the bronze layer queryable
directly from Athena or Redshift Spectrum, and is the handoff point into
Phase 3's warehouse load — see `docs/warehouse_portability.md`.

## Monitoring & alerting

`glue_job.py`'s quarantine-reason counts map directly onto CloudWatch:
publish `quarantine_rate` as a custom CloudWatch metric per job run (via
`put-metric-data` or Glue's built-in job metrics), and put a CloudWatch
Alarm on it that publishes to an SNS topic above the same threshold used
locally (`QUARANTINE_RATE_ALERT_THRESHOLD`, default 5%). The DAG's
`send_alert()` already supports a `SLACK_WEBHOOK_URL` env var — in
production that's either an SNS→Lambda→Slack-webhook chain, or SNS→AWS
Chatbot posting directly into a Slack channel with no Lambda needed.

## Concurrency & cost

- `Maximum concurrent runs = 1` on the job — the local job's intra-batch
  dedup logic and the bookmark mechanism both assume single-writer
  semantics; concurrent runs against the same bookmark state would race.
- 1 DPU, small timeout (5-10 min) is plenty at this volume; alarm on job
  duration as an early signal that it's time to move to PySpark ETL.
