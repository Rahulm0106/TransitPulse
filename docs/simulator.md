# Telemetry Simulator

`simulator/` generates synthetic GPS/telemetry events for a fictional bus
fleet operating in Chicago, in the shape of a real AVL (automatic vehicle
location) feed. It exists to give every downstream layer of this project
something realistic — and *known* — to work against: the quality framework
(Phase 5) and ML anomaly detector (Phase 7) are graded against the exact
ground truth this simulator logs, not guesswork.

Run it with:

```bash
python -m simulator.simulate --duration-sec 120
```

> **On the web app the generated loops are drawn on real CTA routes.** The simulator itself still
> produces generated loops. `export/real_routes.py` pairs each loop with a real route when the
> snapshot is exported and places buses at the same progress along the real line. See the README.

## Fleet & routes

- 50 buses (`BUS001`-`BUS050`) spread evenly across 10 routes (`R01`-`R10`),
  5 buses per route.
- Each route is a closed loop radiating out from a downtown-Chicago origin
  (41.8781, -87.6298): an outbound leg on a bearing spaced 36° apart from
  its neighbors, an inbound leg back on a slightly different bearing so it
  reads as a loop rather than a there-and-back line, and a sinusoidal
  "wiggle" so the polyline isn't a perfectly straight ray. Every route
  starts and ends at exactly the same point, so a bus looping the route
  sees no discontinuity at the wrap-around.
- A bus's position is a single cumulative distance value interpolated
  against its route's polyline — this gives smooth, continuous GPS traces
  rather than waypoint-snapping.
- Speed is `base_speed_mph` (randomized 12-26 mph per bus at startup) plus
  per-tick Gaussian jitter, clipped to [0, 45] mph.

## Event schema

One JSON object (or CSV row) per event:

| Field | Type | Notes |
|---|---|---|
| `bus_id` | string | e.g. `BUS001` |
| `route_id` | string | e.g. `R01` |
| `latitude` | float | degrees |
| `longitude` | float | degrees |
| `speed_mph` | float | |
| `heading` | float | degrees, 0-360, bearing of current route segment |
| `timestamp` | string | ISO 8601 with UTC offset |
| `sensor_status` | string | `ok` / `degraded` / `failed` |
| `odometer_km` | float | cumulative distance for that bus |

`sensor_status` has a small (2%) baseline chance of reading `degraded` on
any given tick — this is normal fleet noise, *not* an injected anomaly.

## Anomaly injection (default rate: 2%, `--anomaly-rate`)

Anomalies are physically implausible readings — the pipeline delivered the
record fine, but a real vehicle couldn't have produced it. This is the
class of problem the Isolation Forest (Phase 7) should learn to flag.

| Type | What it does |
|---|---|
| `gps_jump` | Overwrites lat/lon with a random point elsewhere in a wide Chicago bounding box — a GPS "teleport." |
| `impossible_speed` | Overwrites `speed_mph` with a value in [90, 250] — no bus goes that fast. |
| `sensor_dropout` | Overwrites `sensor_status` to `failed`. |
| `stale_timestamp` | Rewinds `timestamp` by 10-60 minutes, simulating a device stuck reporting an old clock value. |

## Data quality defect injection (default rate: 1%, `--defect-rate`)

Defects are pipeline/data-quality problems, independent of vehicle
behavior — the class of problem a schema check or Great Expectations
suite (Phase 5) should catch at the door.

| Type | What it does |
|---|---|
| `null_lat_lon` | Sets `latitude` or `longitude` to `null`. |
| `duplicate_event` | Writes the exact same event twice — identical `bus_id` + `timestamp`. |
| `out_of_order_timestamp` | Sets `timestamp` to 5-90 seconds *before* that bus's previously emitted timestamp, violating monotonic ordering per bus. |
| `missing_field` | Drops one of `speed_mph` / `heading` / `sensor_status` / `odometer_km` from the record entirely (JSON output only — CSV output leaves the cell blank instead, since CSV can't vary its columns per row). |

Anomaly and defect rolls are independent per event, so a small fraction of
events may carry both.

## Ground truth logging

Every run writes to `simulator/ground_truth/`:

- `ground_truth_<run_id>.jsonl` — one line per tampered event: `bus_id`,
  `route_id`, `timestamp`, `anomaly_type` (nullable), `defect_type`
  (nullable). Clean events are not logged here.
- `run_summary_<run_id>.json` — total event count, anomaly/defect counts
  (overall and by type), and the full CLI config used for the run.

This is the answer key later phases score against — e.g. Phase 7's
Isolation Forest reports precision/recall by joining its flagged events
back to this file, not by eyeballing results.

## Output partitioning

Events are buffered and flushed every `--batch-seconds` (default 30s) to
Hive-style date/hour-partitioned files under `--output-dir` (default
`raw/`, simulating an S3 landing zone):

```
raw/dt=2026-07-24/hour=14/events_20260724T140030_00001.json
```

Partitioning is based on each event's own `timestamp`, not wall-clock write
time — so a `stale_timestamp` anomaly correctly lands in an earlier hour
partition than the batch it was written in, and `--format csv` produces the
same partitioning with `.csv` files instead.

## CLI reference

| Flag | Default | Meaning |
|---|---|---|
| `--duration-sec` | 120 | Total simulated duration |
| `--min-interval` / `--max-interval` | 5 / 15 | Seconds between a given bus's events |
| `--anomaly-rate` / `--defect-rate` | 0.02 / 0.01 | Injection probabilities, rolled independently per event |
| `--num-buses` / `--num-routes` | 50 / 10 | Fleet size |
| `--output-dir` | `raw` | Raw landing zone root |
| `--ground-truth-dir` | `simulator/ground_truth` | Ground truth log location |
| `--format` | `json` | `json` (JSONL) or `csv` |
| `--batch-seconds` | 30 | Real-time seconds between file flushes |
| `--speed-factor` | 1.0 | >1 compresses simulated time into less wall-clock time (event timestamps stay consistent with the compressed virtual clock) — useful for generating e.g. a day of history in a few minutes for later phases that need multi-day data |
| `--seed` | none | Set for reproducible runs |

## Known limitations

- Speed/traffic modeling is a simple per-tick Gaussian jitter around a
  per-bus base speed — there's no time-of-day rush-hour effect or
  route-segment-specific congestion. Good enough to produce plausible
  route-performance variation for Phase 6 (geospatial delay scoring), not
  a traffic simulation.
- The flat-earth projection used for route generation is only accurate at
  city scale (routes extend ~6km from downtown); it would not be
  appropriate for a larger geographic area.
