# Case Study: Which Routes Should We Prioritize for Maintenance?

**Audience:** transit agency operations lead / non-technical stakeholder
**Data snapshot used:** one live pipeline run, 2026-07-26 (small sample —
see "Honest caveats" before treating any number here as a real
operational finding)

## The business question

A transit agency has limited maintenance crew hours. Given delay data
and vehicle sensor health data, **which routes should get priority
attention — and is the problem the vehicles or the road?** Those need
different fixes: a vehicle problem needs a mechanic, a road/traffic
problem needs a scheduling change. Treating them the same wastes crew
time on the wrong fix.

## The data

Two mart-layer tables, joined by route:

- `marts.fact_route_performance` — daily delay estimate per route
  (`delay_pct`: how much slower than that route's own typical speed).
- `marts.fact_vehicle_health` — lifetime sensor failure rate per bus,
  rolled up to route level.

```sql
SELECT route_id, ROUND((delay_pct * 100)::numeric, 1) AS delay_pct
FROM marts.fact_route_performance
ORDER BY delay_pct DESC;
```

| Route | Delay % |
|---|---|
| R04 | 61.7% *(flagged — see caveats)* |
| **R03** | **42.8%** |
| **R01** | **41.7%** |
| R08 | 37.9% |
| R06 | 36.4% |
| R05 | 33.3% |
| R07 | 33.1% |
| R02 | 32.6% |
| R09 | 31.7% |
| R10 | 29.5% |

```sql
SELECT bus_id, route_id, ROUND((sensor_failure_rate * 100)::numeric, 1) AS failure_pct
FROM marts.fact_vehicle_health
WHERE total_failed_count > 0
ORDER BY sensor_failure_rate DESC;
```

| Bus | Route | Sensor failure rate |
|---|---|---|
| BUS019 | R09 | 25.0% |
| BUS015 | R05 | 20.0% |
| **BUS041** | **R01** | **16.7%** |

## The insight

**R01 is the clear maintenance-priority route** — it's the only route
that shows up on *both* lists: the 2nd-worst clean delay score (41.7%)
*and* one of only three buses fleet-wide with a flagged sensor
reliability issue (BUS041). That combination is what makes it
actionable: a vehicle on that route is showing real signs of mechanical
trouble, which is plausibly *contributing to* the route's own delay
numbers.

**R03, by contrast, has the worst clean delay score (42.8%) with no
paired vehicle-health signal at all.** That's a materially different
problem — nothing here points to a specific bus needing a mechanic; it
looks more like a traffic or scheduling issue on that corridor. Sending
a maintenance crew to R03 based on the delay number alone would be the
wrong fix.

This is the actual point of joining the two datasets: **delay data alone
tells you *where* it's slow, but not *why* — combining it with vehicle
health data is what lets you tell a mechanical problem from a traffic
problem**, which is exactly the distinction that determines what kind of
fix to dispatch.

## Plain-language summary (for a non-technical stakeholder)

> We looked at which bus routes are running slowest, and separately at
> which buses are showing sensor problems. Route R01 is the one place
> where both point to the same thing — it's running noticeably slower
> *and* has a bus (BUS041) showing early signs of a mechanical issue. We'd
> recommend that as the priority for a maintenance check.
>
> Route R03 is actually running even slower than R01, but none of its
> buses show any sensor problems — so that's more likely a traffic or
> schedule issue than something a mechanic can fix, and sending a
> maintenance crew there probably wouldn't help.
>
> Bottom line: don't just look at "which route is slow" — look at
> whether a slow route also has a sick bus on it. That's the difference
> between a five-minute fix and a wasted service call.

## Honest caveats

- **This is a small, short-session sample** (a few hundred events across
  ~30-60 seconds of simulated time per route/bus), not a real
  operational dataset — treat this as a demonstration of the
  *methodology* (joining delay + health signals to distinguish problem
  types), not as an actual maintenance recommendation.
- **R04 was excluded from the delay ranking** rather than reported at
  face value: its 61.7% delay score is inflated by a single
  `impossible_speed` sensor anomaly hitting that route's small sample
  (25 events) during this snapshot — see `docs/geospatial.md` and
  `fact_route_performance.sql`'s own comment for why the free-flow
  baseline is deliberately capped to limit (not eliminate) this effect at
  small sample sizes. A real analysis would either exclude the affected
  reading before aggregating or wait for a larger sample to dilute it;
  reporting a route as "62% delayed" off one bad sensor reading would be
  a real, embarrassing mistake to bring to a stakeholder meeting, so this
  case study didn't.
- Bus-level failure rates here are based on as few as 4-6 total events
  per bus — real enough to demonstrate the join, too small to be
  statistically meaningful on their own.
