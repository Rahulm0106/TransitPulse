# Geospatial Route Delay Analysis

`geospatial/route_delay_analysis.py` reconstructs route geometries
directly from raw GPS traces (not from the simulator's own internal
route definitions — a real pipeline wouldn't have access to that ground
truth), scores each reconstructed segment for congestion, classifies it
into a red/yellow/green delay band, and writes the result to
`geospatial.route_delay_zones` in PostGIS.

Run it with:

```bash
python -m geospatial.route_delay_analysis
```

## Route geometry reconstruction

For each `(route_id, bus_id)`, GPS points are sorted chronologically and
connected into a path — *unless* two consecutive points are farther
apart than `JUMP_THRESHOLD_KM` (0.5 km), in which case the trace splits
into a new run instead of drawing a straight line between them. This
single rule handles two distinct problems in the data:

1. **`gps_jump` anomalies** — a teleported point that must not be drawn
   as a real path segment.
2. **Lap completion** — routes are closed loops (`simulator/routes.py`),
   so a bus that finishes a full loop within the observation window
   would otherwise "wrap" back to its start, drawing a long false chord
   across the map.

Each resulting run is chunked into zones of up to 8 points, so the
output table holds a manageable number of short multi-point LineStrings
— coarse enough to be a meaningful "segment," fine enough to localize a
slowdown.

## Delay scoring — and why it's not fact_route_performance's baseline

Each zone's speed is computed from **GPS displacement / elapsed time**,
not from the raw event's own reported `speed_mph` field. This is a
deliberate independent cross-check of the instrument reading, and it has
a useful side effect: `impossible_speed` anomalies only overwrite the
*reported* `speed_mph` column (see `simulator/injectors.py`) — they never
touch lat/lon — so they're invisible to a GPS-derived speed calculation.
This pipeline needs no special-case handling for them at all, unlike
Phase 4's `fact_route_performance`, which aggregates the reported column
directly and therefore does need one (see below).

Each route's free-flow baseline is the **90th percentile of its own
zones' GPS-derived speeds** — a standard traffic-engineering proxy for
free-flow speed, robust to a handful of slow outliers.

This is deliberately a *different* baseline than
`marts.fact_route_performance.route_free_flow_speed_mph`. That mart value
is `MAX(speed_mph)` capped at 65 mph specifically to exclude
`impossible_speed` anomalies from polluting an aggregate — a guard-rail
for a different metric, not a genuine free-flow reference. Reusing it
here would have been wrong: with real cruising speeds around 12-30 mph,
a 65 mph denominator would classify nearly every segment as severely
delayed regardless of actual conditions. The script loads
`fact_route_performance` and prints a side-by-side comparison at the end
of each run for exactly this reason — the discrepancy is real and worth
seeing:

```
route_id  geospatial_baseline_p90_mph  mart_free_flow_capped_mph
     R01                         23.8                       65.0
     R02                         26.5                       65.0
     ...
```

`delay_score = max(baseline - segment_speed, 0) / baseline`, banded:

| Band | `delay_score` | Meaning |
|---|---|---|
| green | < 0.15 | within 15% of this route's own typical speed |
| yellow | 0.15 - 0.35 | moderate slowdown |
| red | ≥ 0.35 | significant slowdown |

## Reading the exported map

`docs/route_delay_map.png` is a static sanity-check plot (plain
matplotlib, no basemap tiles — no network dependency to fetch them).

**Important calibration note**: the simulator has no spatial traffic
model — no route position is inherently "slower" than another. Each
bus's speed is `base_speed_mph` (randomized once per bus, 12-26 mph)
plus per-tick jitter, with no dependence on where it is along the route.
So the map's color pattern isn't "downtown is congested" — it reflects
*which bus* (fast or slow, by chance) happened to cover *which arc* of
the route during the observation window, since bus start positions are
randomized along the route and each bus only covers a partial arc in a
typical run.

The gate-test question is therefore not "does red cluster somewhere
sensible geographically" (it has no reason to, given the simulator), but
**"is the coloring spatially coherent rather than random noise"** — i.e.,
does a single bus's contiguous trace get a consistent color, showing the
score is picking up a real, stable per-bus speed difference rather than
flickering on measurement noise point-to-point. In the exported map,
each arc is visibly one solid color end-to-end (occasionally two colors
where two different buses covered adjacent stretches), not a speckled
mix — that's the actual signal this map validates.

Verified run: 1,269 zones across 10 routes, distributed 534 green / 454
yellow / 281 red — a reasonable spread, not degenerate (not everything
in one band, not random per-point flickering).

## Known limitations

- No basemap/street context — pure lat/lon plot. `contextily` could add
  real map tiles if network access is available at render time; skipped
  here to keep the artifact reproducible without an internet dependency.
- The 8-point zone chunk size and 0.5 km jump threshold are reasonable
  defaults for this simulator's event rate (5-15s/bus) and speed range,
  not universally-correct constants — they'd need retuning against a
  real AVL feed's actual sampling rate and speed distribution.
- `route_delay_zones` is fully rebuilt (`TRUNCATE` + re-insert) on every
  run, not incrementally updated — appropriate at this data volume, not
  meant to scale to a large historical archive without partitioning.
