# Objections and answers

**"Is the data real?"**
Part of it. Route numbers, street names, route paths and ridership are real CTA data. Bus
positions, speeds, sensor readings and faults are simulated, because agencies do not publish
them. In a pilot your own feeds replace the simulated part. The site labels which is which.

**"Why not just use spreadsheets?"**
You can, for one comparison. The cost shows up when someone has to rebuild it every month, when
two people get different answers, or when a bad reading slips through. TransitPulse keeps the
comparison, the checks and the audit trail in one place.

**"How accurate is the anomaly detection?"**
In the demo it has about 72% precision and 72% recall. It catches 99% of sensor dropouts, 85%
of GPS jumps and 76% of impossible speeds, but only about 25% of stale timestamps. Those scores
are measured against faults we injected on purpose; on real data you would not have that answer
key, so we would agree how to grade it together in a pilot.

**"What does it do with our data?"**
In a pilot, you choose what to share and where it is stored. Records that fail checks are kept
in quarantine with the reason, not deleted. We would agree retention and access before any feed
is connected.

**"Does it replace our scheduling or CAD system?"**
No. It reads from your feeds and shows where to look. It does not issue instructions to
vehicles or make staffing decisions.

**"What if our feeds look different?"**
Expect some mapping work in the first week. That is what the pilot is for, and the rejected
records tell us exactly where the formats differ.

**"Who maintains it?"**
In a pilot, we do. For a longer deployment we would agree support and who owns the checks.

**"What does it cost?"**
Not decided. A pilot is scoped by number of routes and feeds. See the [ROI sketch](05-roi-sketch.md)
for how to frame value with your own numbers.

**"Has this been used at a real agency?"**
No. It is a working demonstration on real CTA ridership and routes with simulated vehicle data.
We would say so, and propose a pilot to prove it on yours.
