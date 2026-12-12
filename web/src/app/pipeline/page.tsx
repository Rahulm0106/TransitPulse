import type { Metadata } from "next";
import { readData, type AnomaliesFile } from "@/lib-data";

export const metadata: Metadata = { title: "How it works · TransitPulse" };

const stack = [
  ["Simulator", "Python, Faker", "Generates GPS and sensor readings for 50 buses on 10 routes, with known injected faults."],
  ["Real routes", "City of Chicago open data, shapely", "Pairs each simulated route with a real CTA route and places the buses on its actual path when the snapshot is exported. Speeds and anomalies are untouched."],
  ["Ingestion", "Pandas, Parquet", "A local stand-in for an AWS Glue job: validates records, quarantines bad ones, writes the bronze layer."],
  ["Real data", "Socrata API, requests", "Downloads 1.1M rows of real CTA bus ridership at run time, validates them and loads them with an idempotent upsert. The raw data is not stored in the repo."],
  ["Warehouse", "Postgres + PostGIS", "Idempotent loads, so re-running a batch never duplicates rows."],
  ["Transformation", "dbt", "Staging, intermediate and mart models with tests."],
  ["Quality", "Great Expectations", "Critical and warning checks, plus a quality report."],
  ["Geospatial", "GeoPandas, PostGIS", "Finds slow stretches along each route."],
  ["Machine learning", "scikit-learn", "Isolation Forest for anomalies and a gradient boosting delay model."],
  ["Orchestration", "Apache Airflow", "Runs the steps in order and stops on a failed gate."],
  ["Dashboards", "Grafana, Looker Studio, this site", "Operations, business and public views of the same data."],
];

const diagrams = [
  { id: "system", title: "The whole system", ratio: "660 / 322",
    why: "Readings are validated, loaded into one warehouse, then modelled, checked and analysed there. The public site reads a frozen export, so there is no database or server to keep running." },
  { id: "batch", title: "What happens to one batch", ratio: "660 / 269",
    why: "A bad record is set aside with its reason and the rest carry on. A failed test stops the run. Too many rejects raise an alert, because that usually means something upstream broke." },
  { id: "real-vs-simulated", title: "What is real and what is simulated", ratio: "660 / 325",
    why: "Agencies publish ridership and route paths but not vehicle telemetry, so the buses are simulated and drawn on real routes. A pilot would swap in the agency's own feeds." },
];

export default async function Pipeline() {
  const a = await readData<AnomaliesFile>("anomalies.json");
  const d = a.delay_model, m = a.evaluation.metrics;
  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Architecture</p>
        <h1>How it works</h1>
        <p className="tp-lede">An end-to-end data platform: from raw readings to governed, tested tables to the pages on this site.</p>
      </header>

      {diagrams.map((g) => (
        <section className="tp-section" key={g.id}>
          <h2>{g.title}</h2>
          <p style={{ maxWidth: "68ch" }}>{g.why}</p>
          <iframe className="tp-diagram" title={`${g.title} diagram`} src={`/diagrams/${g.id}.html?embed=1&theme=light`} loading="lazy" style={{ aspectRatio: g.ratio }} />
          <p className="tp-note">
            <a href={`/diagrams/${g.id}.html`} target="_blank" rel="noopener noreferrer">Open full screen</a> to trace a route through it, search for a part and zoom.
          </p>
        </section>
      ))}

      <section className="tp-section">
        <h2>Tools and why they are here</h2>
        <div className="tp-tablewrap">
          <table className="tp-table">
            <thead><tr><th>Layer</th><th>Tools</th><th>Role</th></tr></thead>
            <tbody>{stack.map(([l, t, r]) => <tr key={l}><td>{l}</td><td style={{ whiteSpace: "nowrap" }}>{t}</td><td>{r}</td></tr>)}</tbody>
          </table>
        </div>
      </section>

      <section className="tp-section">
        <h2>Measured results</h2>
        <div className="tp-grid2">
          <div className="tp-card">
            <h3>Anomaly detector</h3>
            <p className="tp-note" style={{ margin: "6px 0" }}>Precision {m.precision.toFixed(3)}, recall {m.recall.toFixed(3)}, F1 {m.f1.toFixed(3)} on {a.evaluation.total_events.toLocaleString("en-US")} readings. The contamination setting of {a.evaluation.chosen_contamination} came from a sweep, not a guess. Recall ranges from 0.99 for sensor dropouts to 0.25 for stale timestamps.</p>
          </div>
          <div className="tp-card">
            <h3>Delay model</h3>
            <p className="tp-note" style={{ margin: "6px 0" }}>
              The boosted-tree model scored MAE {d.gbm.mae.toFixed(4)} against {d.naive_baseline.mae.toFixed(4)} for a simple historical average, so it {d.gbm_beats_naive_mae ? "beats" : "does not beat"} the baseline. It trained on {d.train_rows} hourly rows, which is small. The result is reported as measured.
            </p>
          </div>
        </div>
        <p className="tp-note">These results are on simulated vehicle data; ridership and routes are real CTA data. The simulator has no rush-hour pattern, so route differences are small by design.</p>
      </section>

      <section className="tp-section">
        <h2>Links</h2>
        <ul style={{ margin: 0, paddingLeft: 18 }}>
          <li><a href="https://github.com/Rahulm0106/TransitPulse" target="_blank" rel="noopener noreferrer">Source code on GitHub</a></li>
          <li><a href="https://youtu.be/X-sdYQ67tuA" target="_blank" rel="noopener noreferrer">Project walkthrough video</a></li>
          <li><a href="https://datastudio.google.com/reporting/d814ba1e-2f52-4040-a8bb-89980d1e5c1b" target="_blank" rel="noopener noreferrer">Business dashboard in Looker Studio</a></li>
        </ul>
      </section>
    </main>
  );
}
