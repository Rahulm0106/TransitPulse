import type { AnomaliesFile, Meta, Quality, Ridership, RoutesFile, Vehicle } from "@/lib-data";

/* Course content is computed from the snapshot, so lessons and quiz answers stay correct when the data changes. */

export type Lesson = { id: string; title: string; paragraphs: string[]; link: { href: string; label: string } };
export type Question = { id: string; q: string; options: string[]; answer: number; why: string };
export type Course = {
  slug: string; title: string; role: string; blurb: string; minutes: number;
  lessons: Lesson[]; quiz: Question[]; checklist: string[];
};
export type LearnData = {
  meta: Meta; routes: RoutesFile["routes"]; ridership: Ridership; anomalies: AnomaliesFile; vehicles: Vehicle[]; quality: Quality;
};

const pct = (x: number) => `${Math.round(x * 100)}%`;
const fmt = (n: number) => n.toLocaleString("en-US");
const TYPE_NAME: Record<string, string> = {
  gps_jump: "GPS jump", impossible_speed: "Impossible speed", sensor_dropout: "Sensor dropout", stale_timestamp: "Stale timestamp",
};
const DAY_NAME: Record<string, string> = { weekday: "Weekday", saturday: "Saturday", sunday_holiday: "Sunday and holiday" };

/** Four options built from a set of labelled values: the extreme one is the answer. Options are listed in a fixed order, not shuffled. */
function pickExtreme<T>(items: T[], score: (t: T) => number, label: (t: T) => string, want: "min" | "max") {
  const sorted = [...items].sort((a, b) => score(a) - score(b));
  const target = want === "min" ? sorted[0] : sorted[sorted.length - 1];
  const others = sorted.filter((x) => x !== target);
  const step = Math.max(1, Math.floor(others.length / 3));
  const picks = [others[0], others[step], others[Math.min(others.length - 1, step * 2)]].filter((x, i, a) => x && a.indexOf(x) === i);
  const four = [target, ...picks].slice(0, 4).sort((a, b) => label(a).localeCompare(label(b), "en", { numeric: true }));
  return { options: four.map(label), answer: four.indexOf(target), target };
}

export function buildCourses(d: LearnData): Course[] {
  const { meta, routes, ridership: rid, anomalies, vehicles, quality } = d;
  const ratio = (k: string) => rid.day_type.find((x) => x.day_type === k)?.ratio ?? 0;
  const byRid = new Map(rid.routes.map((r) => [r.route_id, r]));
  const scorecard = routes
    .map((r) => ({ id: r.route_id, name: r.name ?? r.route_id, speed: r.typical_speed_mph, slow: r.avg_slowdown_pct, rec: byRid.get(r.route_id)?.recovery_ratio ?? null }))
    .filter((r) => r.rec !== null) as { id: string; name: string; speed: number; slow: number; rec: number }[];
  const label = (r: { id: string; name: string }) => `${r.id} ${r.name}`;
  const dayTypes = ["weekday", "saturday", "sunday_holiday"];
  const bestDay = dayTypes.reduce((a, b) => (ratio(a) >= ratio(b) ? a : b));
  const worstDay = dayTypes.reduce((a, b) => (ratio(a) <= ratio(b) ? a : b));
  const lowRec = pickExtreme(scorecard, (r) => r.rec, label, "min");
  const slowest = pickExtreme(scorecard, (r) => r.speed, label, "min");
  const mostSlowdown = pickExtreme(scorecard, (r) => r.slow, label, "max");
  const worstBus = pickExtreme(vehicles, (v) => v.sensor_failure_rate, (v) => `${v.bus_id} on route ${v.route_id}`, "max");
  const tests = quality.dbt.tests.filter((t) => t.kind === "test");
  const testsPassed = tests.filter((t) => t.status === "pass").length;
  const snap = quality.snapshots[quality.snapshots.length - 1];
  const rejected = snap.glue_quarantine_count;
  const rejectedPct = (rejected / (snap.raw_row_count + rejected)) * 100;
  const m = anomalies.evaluation.metrics;
  const recallByType = Object.entries(anomalies.evaluation.recall_by_anomaly_type).sort((a, b) => a[1] - b[1]);
  const [hardType, hardRecall] = recallByType[0];
  const [easyType, easyRecall] = recallByType[recallByType.length - 1];
  const around = (v: number, pos: 0 | 1 | 2 | 3) => {
    const sets = [[v, v + 8, v + 18, v + 30], [v - 10, v, v + 10, v + 20], [v - 20, v - 10, v, v + 15], [v - 35, v - 20, v - 10, v]];
    return sets[pos].map((n) => `${Math.min(99, Math.max(1, n))}%`);
  };
  /** Moves the correct option of a text question to a chosen slot, so answers are not always in the same place. */
  const place = (q: Question, slot: number): Question => {
    const right = q.options[q.answer];
    const rest = q.options.filter((_, i) => i !== q.answer);
    const options = [...rest.slice(0, slot), right, ...rest.slice(slot)];
    return { ...q, options, answer: slot };
  };
  const medianPct = Math.round(rid.median_recovery * 100);
  const precisionPct = Math.round(m.precision * 100);

  const planner: Course = {
    slug: "planner", title: "Where service is lagging", role: "Service planner", minutes: 10,
    blurb: "Read ridership recovery by route and day, and decide which routes to look at first.",
    lessons: [
      { id: "recovery", title: "What recovery means", link: { href: "/ridership", label: "Open Ridership recovery" }, paragraphs: [
        "Recovery compares a route's average weekday riders over the latest 12 months with 2019, the last normal year. 100% means the route carries as many riders as before the pandemic.",
        `The typical route (the median) is at ${pct(rid.median_recovery)}. Only ${pct(rid.share_above_2019)} of the ${rid.operating_routes} routes that ran in both periods are at or above 2019.`,
        "These figures are real CTA data. A low ratio means riders fell or service changed. The data cannot say which.",
      ] },
      { id: "daytype", title: "Weekdays against weekends", link: { href: "/ridership", label: "See recovery by day of the week" }, paragraphs: [
        `Weekdays are at ${pct(ratio("weekday"))} of 2019, Saturdays at ${pct(ratio("saturday"))} and Sundays and holidays at ${pct(ratio("sunday_holiday"))}.`,
        `${DAY_NAME[bestDay]} riding has recovered most and ${DAY_NAME[worstDay].toLowerCase()} riding least. That points toward testing weekday peak service and protecting weekend frequency, before any cuts are made.`,
      ] },
      { id: "scorecard", title: "Reading the route scorecard", link: { href: "/", label: "Open the route scorecard" }, paragraphs: [
        `The briefing's scorecard lists ten major routes, lowest recovery first. ${lowRec.target.name} (route ${lowRec.target.id}) is at ${pct(lowRec.target.rec)}.`,
        "Ridership is real. Speed and flags beside it are from the simulated fleet on each route's real path, so use them to learn the tool, not to judge a real route.",
      ] },
    ],
    quiz: [
      { id: "p1", q: "Which day type has recovered the most against 2019?", options: dayTypes.map((k) => DAY_NAME[k]), answer: dayTypes.indexOf(bestDay), why: `${DAY_NAME[bestDay]} ridership is at ${pct(ratio(bestDay))} of 2019.` },
      { id: "p2", q: "About what share of its 2019 weekday riders does the typical route carry now?", options: around(medianPct, 1), answer: 1, why: `The median route is at ${pct(rid.median_recovery)}.` },
      place({ id: "p3", q: `Route ${lowRec.target.id} is at ${pct(lowRec.target.rec)} of 2019. What can you conclude?`, options: ["Riders left for good", "Riders fell or service changed; check before acting", "The route should be cut", "The data must be wrong"], answer: 1, why: "A recovery ratio compares ridership only. It cannot separate lost riders from service changes." }, 3),
      { id: "p4", q: "Which of these routes has recovered the least?", options: lowRec.options, answer: lowRec.answer, why: `${label(lowRec.target)} is lowest at ${pct(lowRec.target.rec)}.` },
      place({ id: "p5", q: "Which action does the day-of-week pattern point toward?", options: ["Add weekday peak trips", "Test trimming weekday peak service and protect weekend frequency", "Cut weekend service", "Do nothing until 2030"], answer: 1, why: "Weekends are back to normal while weekdays lag, so weekday peak capacity is where the slack is." }, 0),
    ],
    checklist: [
      "List every route under 80% and check each for a service change.",
      "Compare weekday and weekend frequency on the three lowest routes.",
      "Pick the first route to review and write down why.",
      "Remember this is ridership only. It says nothing about delays.",
    ],
  };

  const controller: Course = {
    slug: "controller", title: "Spotting slow stretches", role: "Operations controller", minutes: 8,
    blurb: "Use the live map to find where buses slow down, and tell a delay from an unreliable reading.",
    lessons: [
      { id: "map", title: "Reading the live map", link: { href: "/map", label: "Open the live map" }, paragraphs: [
        "Dots are simulated buses on real CTA routes. Blue is 17 mph or faster, amber 10 to 17 mph and red under 10 mph.",
        "Press play to replay 40 hours. Pick a route to zoom to it, or pick a bus to follow it.",
      ] },
      { id: "slow", title: "What a slow stretch is", link: { href: "/map", label: "Turn slow stretches on and off" }, paragraphs: [
        `The geospatial step found ${fmt(meta.delay_zones)} slow stretches. Each one scores a short segment against that route's own free-flow speed, then colours it red, yellow or green by how far below it the bus ran.`,
        "The speed comes from GPS movement over time, not the bus's reported speed, so a faulty speedometer cannot create a false delay.",
      ] },
      { id: "flags", title: "A flagged reading is not a delay", link: { href: "/anomalies", label: "See flagged readings" }, paragraphs: [
        "A red ring on the map is a reading the anomaly detector does not trust, such as a GPS jump. It does not mean traffic.",
        "Flagged readings are left out when the buses are drawn moving, so a ring does not move the bus.",
      ] },
    ],
    quiz: [
      place({ id: "c1", q: "What does a red bus dot mean?", options: ["Under 10 mph", "Flagged by the detector", "Out of service", "Over 17 mph"], answer: 0, why: "Dot colour is speed: blue 17+, amber 10 to 17, red under 10 mph." }, 2),
      place({ id: "c2", q: "What does a red ring around a point mean?", options: ["A traffic jam", "A reading the detector flagged as unreliable", "A bus breakdown", "A route change"], answer: 1, why: "Rings mark flagged readings. They are not delays." }, 3),
      { id: "c3", q: "Which of these routes has the lowest typical speed?", options: slowest.options, answer: slowest.answer, why: `${label(slowest.target)} runs at ${slowest.target.speed.toFixed(1)} mph, the lowest of the ten.` },
      { id: "c4", q: "Which route has the largest average slowdown against its own typical speed?", options: mostSlowdown.options, answer: mostSlowdown.answer, why: `${label(mostSlowdown.target)} averages ${(mostSlowdown.target.slow * 100).toFixed(1)}% below its typical speed.` },
      place({ id: "c5", q: "What are the buses on this map?", options: ["Live CTA buses", "Simulated buses on real CTA routes", "Last week's real positions", "Random points"], answer: 1, why: "Routes are real. Positions, speeds and sensor readings are simulated." }, 0),
    ],
    checklist: [
      "Filter the map to the slowest route and replay a full day.",
      "Note the hours when red stretches cluster.",
      "Check whether those stretches sit near flagged rings before treating them as delays.",
      "Follow one bus end to end and read its speed along the way.",
    ],
  };

  const maintenance: Course = {
    slug: "maintenance", title: "Which buses need a check", role: "Fleet maintenance", minutes: 8,
    blurb: "Find buses with unreliable sensors and know which faults the detector misses.",
    lessons: [
      { id: "rate", title: "Sensor failure rate", link: { href: "/routes", label: "Open Routes & fleet" }, paragraphs: [
        "A bus's failure rate is the share of its readings that report a failed sensor. Downtime is estimated from the gaps those failures leave.",
        `${worstBus.target.bus_id} on route ${worstBus.target.route_id} is highest at ${(worstBus.target.sensor_failure_rate * 100).toFixed(1)}%.`,
      ] },
      { id: "types", title: "The four faults and how well each is caught", link: { href: "/anomalies", label: "Open the anomaly explorer" }, paragraphs: [
        `The detector catches ${pct(easyRecall)} of ${TYPE_NAME[easyType].toLowerCase()} faults but only ${pct(hardRecall)} of ${TYPE_NAME[hardType].toLowerCase()} faults.`,
        "These faults were injected on purpose, so the detector can be graded exactly. Real fleets would not give you that answer key.",
      ] },
      { id: "act", title: "What to do with it", link: { href: "/anomalies", label: "Filter by fault type" }, paragraphs: [
        `Work from the highest failure rates down. A fault type with low recall, like ${TYPE_NAME[hardType].toLowerCase()}, needs a manual check because the detector will often miss it.`,
      ] },
    ],
    quiz: [
      { id: "m1", q: "Which bus has the highest sensor failure rate?", options: worstBus.options, answer: worstBus.answer, why: `${worstBus.target.bus_id} is highest at ${(worstBus.target.sensor_failure_rate * 100).toFixed(1)}%.` },
      place({ id: "m2", q: "What is a bus's sensor failure rate?", options: ["Its share of readings reporting a failed sensor", "Its breakdowns per month", "Its average speed", "The age of the bus"], answer: 0, why: "It is failed readings divided by all readings for that bus." }, 1),
      { id: "m3", q: "Which fault does the detector catch least often?", options: Object.keys(TYPE_NAME).map((k) => TYPE_NAME[k]), answer: Object.keys(TYPE_NAME).indexOf(hardType), why: `${TYPE_NAME[hardType]} is caught ${pct(hardRecall)} of the time.` },
      { id: "m4", q: "Which fault does it catch best?", options: Object.keys(TYPE_NAME).map((k) => TYPE_NAME[k]), answer: Object.keys(TYPE_NAME).indexOf(easyType), why: `${TYPE_NAME[easyType]} is caught ${pct(easyRecall)} of the time.` },
      { id: "m5", q: "Of the readings the detector flags, about what share are real anomalies?", options: around(precisionPct, 3), answer: 3, why: `That is precision: ${pct(m.precision)}. The rest are false alarms.` },
    ],
    checklist: [
      "Open the five buses with the highest failure rate.",
      `Schedule manual checks for faults the detector misses, starting with ${TYPE_NAME[hardType].toLowerCase()}.`,
      "Compare a flagged bus's reported speed with its GPS-derived speed.",
      "Record which buses show up in more than one list.",
    ],
  };

  const dataLead: Course = {
    slug: "data-lead", title: "Trusting the numbers", role: "Data lead", minutes: 8,
    blurb: "See what is checked, what is rejected, and how accurate the detector really is.",
    lessons: [
      { id: "checks", title: "Three checkpoints", link: { href: "/quality", label: "Open Data quality" }, paragraphs: [
        "Every batch is checked three times: records are validated on arrival, dbt tests the models, and Great Expectations checks the warehouse tables.",
        `In this snapshot ${testsPassed} of ${tests.length} dbt tests passed and the Great Expectations run ${snap.ge_last_run_success ? "passed" : "failed"}.`,
      ] },
      { id: "quarantine", title: "What gets rejected", link: { href: "/quality", label: "See rejection reasons" }, paragraphs: [
        `${fmt(rejected)} records (${rejectedPct.toFixed(1)}%) were rejected on arrival. They are kept in quarantine, not deleted, so someone can see why.`,
        "An alert fires if the rejection rate goes above 5%.",
      ] },
      { id: "accuracy", title: "How accurate the detector is", link: { href: "/anomalies", label: "Open the anomaly explorer" }, paragraphs: [
        `Precision is ${pct(m.precision)}, recall is ${pct(m.recall)} and F1 is ${m.f1.toFixed(3)}. It missed ${fmt(m.false_negatives)} real anomalies and raised ${fmt(m.false_positives)} false alarms.`,
        "Both numbers are graded against faults the simulator injected. On a real fleet you would not have that answer key.",
      ] },
    ],
    quiz: [
      { id: "d1", q: "At how many points is each batch checked?", options: ["One", "Two", "Three", "Five"], answer: 2, why: "Arrival validation, dbt tests and Great Expectations." },
      { id: "d2", q: "About what share of readings were rejected on arrival?", options: [`${(rejectedPct / 4).toFixed(1)}%`, `${(rejectedPct * 4).toFixed(1)}%`, `${rejectedPct.toFixed(1)}%`, `${(rejectedPct * 12).toFixed(1)}%`], answer: 2, why: `${fmt(rejected)} rejected records is ${rejectedPct.toFixed(1)}% of the total.` },
      place({ id: "d3", q: "What fires if the rejection rate goes above 5%?", options: ["Nothing", "An alert", "The site shuts down", "Records are deleted"], answer: 1, why: "The ingestion step alerts above 5% rejected." }, 3),
      place({ id: "d4", q: `The detector's recall is ${pct(m.recall)}. What does that mean?`, options: ["It flags 72% of all readings", `It catches ${pct(m.recall)} of the real anomalies`, `${pct(m.recall)} of flags are right`, "It is right 72% of the time overall"], answer: 1, why: `Recall is the share of real anomalies caught. ${pct(m.precision)} is precision, the share of flags that are right.` }, 0),
      place({ id: "d5", q: "What happens to a rejected record?", options: ["It is deleted", "It is kept in quarantine", "It is fixed automatically", "It is loaded anyway"], answer: 1, why: "Rejects are quarantined, with the reason, not deleted." }, 2),
    ],
    checklist: [
      "Read the three rejection reasons and the share for each.",
      "Check the alert threshold fits your own tolerance.",
      "Note that accuracy here depends on injected faults, and ask how you would grade a real feed.",
      "Look at which dbt tests cover the tables you rely on.",
    ],
  };

  return [planner, controller, maintenance, dataLead];
}
