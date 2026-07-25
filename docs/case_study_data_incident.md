# Case Study: Data Incident — Elevated Anomaly/Defect Rate

**Date:** 2026-07-25
**Trigger:** Deliberate — this was a controlled test of the quality framework built in Phase 5, not a real production incident. Documented step-by-step while fresh, as the project plan asks, because the investigation process is the artifact that matters for an interview, not the fact that it was staged.

## Setup

Ran the simulator with anomaly and defect rates turned up far past their
2%/1% defaults, to see whether the pipeline's quality layers would
actually catch a bad batch or just quietly wave it through:

```bash
python3 -m simulator.simulate --duration-sec 30 --batch-seconds 8 \
  --anomaly-rate 0.30 --defect-rate 0.30 --seed 999
```

Result: 144 events, **46 anomalies (32%)**, **50 defects (35%)** —
i.e. roughly a third of every event was tampered with in some way, an
order of magnitude past what the pipeline is tuned to tolerate.

Triggered `telemetry_ingestion` immediately after.

## What happened, task by task

| Task | Result | Why |
|---|---|---|
| `sense_new_files` → `run_glue_job` | ✅ success | Structural validation (Phase 2) caught its slice of the mess: 38 of ~282 raw records quarantined (`missing_field`, `null_lat_lon`, `duplicate_bus_timestamp`). |
| `validate_row_counts` | ✅ success | rows_in still reconciled to clean + quarantined — nothing silently dropped. |
| `load_to_warehouse` | ✅ success | Loaded the 267 rows that passed Glue's structural check — including anomalies that pass through *by design* (see `ingestion/glue_job.py`'s module docstring: physically-implausible-but-well-typed readings are deliberately not filtered here, so Phase 7's ML detector has something real to find). |
| `run_dbt_build` | ✅ success | Models and dbt's own tests don't check physical plausibility of individual readings, so this passed. |
| `run_ge_checkpoint` | ❌ **failed** | Caught it. See below. |
| `generate_quality_report` | ✅ success (`trigger_rule=all_done`) | Ran anyway and recorded the spike — this is the point of that trigger rule. |
| `check_quarantine_rate` | ❌ **failed** | Quarantine rate 38/267 ≈ 14.2%, way past the 5% alert threshold. |

Two independent layers caught the same underlying problem from two
different angles, exactly as the architecture intends: `check_quarantine_rate`
flagged the *ingestion-layer* rejection rate; `run_ge_checkpoint` flagged
a *warehouse-layer* content problem after data had already passed
structural validation.

## Root cause: what GE actually caught

```json
{
  "success": false,
  "total_expectations": 13,
  "total_failed": 1,
  "critical_failures": [
    {
      "suite": "raw_vehicle_events",
      "expectation_type": "expect_column_values_to_be_between",
      "kwargs": { "column": "speed_mph", "mostly": 0.97, "min_value": 0.0, "max_value": 90.0 },
      "unexpected_percent": 4.12,
      "unexpected_count": 11
    }
  ]
}
```

11 of 267 rows (4.12%) had `speed_mph` outside [0, 90] — `impossible_speed`
anomalies (90-250 mph, injected by `simulator/injectors.py`) that Glue's
schema validation correctly let through, because they're structurally
valid numbers, just physically absurd ones.

**Why didn't the lat/lon bounding-box check also fail**, given `gps_jump`
anomalies were presumably in this batch too? Both `expect_column_values_to_be_between`
checks on latitude/longitude use `mostly=0.97` (see below) — this run's
gps_jump events apparently stayed under that 3% tolerance individually,
even though combined with everything else the batch was clearly bad.
That's a real, useful signal on its own: it shows the two checks are
independently calibrated, not just one blunt "is anything weird" trigger.

## Why `mostly=0.97`, not a strict check — and a bug that surfaced building it

The first version of `raw_vehicle_events`'s lat/lon and speed checks used
GE's default strict threshold (`mostly=1.0` — any violation fails). That
was wrong, and I caught it *before* running this incident test, not after:
Phase 2's own architecture deliberately lets `gps_jump`/`impossible_speed`
anomalies through to the warehouse at the simulator's *default* 2%
anomaly rate, split across 4 anomaly types (~0.5-1% background rate per
check). A strict check would have failed on nearly every normal run,
making "critical" the wrong severity for something that's expected
background noise, not a real defect. Fixed by adding `mostly=0.97`
(tolerate up to 3%) to the lat/lon and speed checks specifically —
generous enough to absorb the ~0.5-1% baseline, strict enough that this
test's 4.12% violation rate still tripped it hard. Uniqueness
(`bus_id`+`timestamp`) stayed strict, correctly — Glue's dedup and the
warehouse's own upsert PK mean a violation there is never expected noise.

**A second, unrelated bug surfaced while verifying this incident**:
`quality_report.py` initially reported `glue_quarantine_count: 0` despite
38 real quarantined records on disk. Cause: its `QUARANTINE_DIR` default
was a bare relative `"quarantine"` string, which resolved against
whatever the Airflow worker's cwd happened to be when `generate_quality_report`
called it as a plain Python function — not necessarily the project root,
unlike every other path in the DAG (which are all built from `PROJECT_ROOT`).
Fixed by defaulting `QUARANTINE_DIR` to an absolute path derived from the
script's own file location. Re-verified after the fix: the report
correctly showed `glue_quarantine_count: 38` and `pct_missing_gps_events: 3.28%`
— both real spikes, both now visible.

## Quality report before/after

| Metric | Clean run (baseline) | Bad-batch run |
|---|---|---|
| `ge_last_run_success` | `true` | `false` |
| `ge_validation_failure_count` | `0` | `1` |
| `glue_quarantine_count` | `0` (that run's quarantine file happened to be empty) | `38` |
| `pct_missing_gps_events` | `0.0%` | `3.28%` |

Full history in `quality/results/quality_report_history.csv`.

## Takeaways

1. **Layered checks catch different failure modes.** Glue's schema
   validation and GE's statistical checks aren't redundant — Glue caught
   structural defects (missing fields, nulls, duplicates) at the door;
   GE caught physically-implausible-but-well-formed values that
   deliberately weren't filtered upstream, since they're the ML
   detector's job in Phase 7. A single check layer would have missed one
   or the other.
2. **Threshold calibration matters more than the check existing at all.**
   A strict (`mostly=1.0`) version of the same expectation would have
   been *more* sensitive but *less* useful — it would have fired on
   normal background noise and trained anyone watching it to ignore
   alerts. `mostly=0.97`, informed by the simulator's actual default
   anomaly rate, only fires on a genuine spike.
3. **Verifying a "does it catch problems" test is itself how you find
   bugs in the test.** The `QUARANTINE_DIR` path bug wouldn't have
   surfaced from a clean run — it only showed up because this test
   produced quarantine files that a *broken* script silently reported
   as zero. Worth remembering next time a monitoring script reports a
   suspiciously clean "0" on a summary metric.
