# TransitPulse: know where service is lagging, and which numbers to trust

## The problem
Transit teams make service decisions from ridership counts, vehicle locations and sensor
readings that arrive messy: duplicates, gaps, jumps and impossible speeds. Planners rebuild
comparisons by hand, controllers cannot tell a delay from a faulty tracker, maintenance finds
bad sensors late, and nobody can show how far to trust the figures.

## What TransitPulse gives each role
| Role | Question answered | Where |
|---|---|---|
| Service planner | Which routes have not recovered, and on which days? | Ridership recovery, Today's briefing |
| Operations controller | Where are buses slowing, and is it real? | Live map |
| Fleet maintenance | Which buses have unreliable sensors? | Routes & fleet, Anomalies |
| Data lead | What was checked, rejected and how accurate is detection? | Data quality, How it works |

Each role also has a short training course with a quiz and a checklist.

## What you see in the demo
- Real CTA ridership shows weekday riding at 82% of 2019, Saturday 96% and Sunday and holiday
  102%. The typical route is at 80%.
- A live map replays 50 buses on ten real CTA routes, with slow stretches and flagged readings.
- Every batch is checked three times: on arrival, by 65 data tests and by warehouse expectations.
  In the demo, 0.8% of records were rejected and kept in quarantine with the reason.
- The anomaly detector reports its own accuracy: about 72% precision and 72% recall, and which
  faults it misses most.

**Be clear about the demo:** routes, paths and ridership are real CTA data. Bus positions,
speeds and faults are simulated. A pilot replaces that with your feeds.

## What we need from you for a pilot
- A sample of vehicle location data (AVL) and schedules (GTFS) for a few routes.
- Passenger counts if you have them.
- One planner and one controller for a weekly 30-minute review.
- Agreement on which questions count as success.

## What a pilot looks like
1. **Week 1:** load your sample feeds, map them to the existing checks.
2. **Weeks 2 to 3:** review what is rejected and flagged with your data lead.
3. **Week 4:** agree what to keep, what to change and what it would take to run on all routes.

## What it is not
It does not replace your scheduling or CAD system, and it does not make staffing decisions. It
shows where to look and how much to trust what you are looking at.
