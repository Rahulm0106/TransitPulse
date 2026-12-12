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

function Flow() {
  const steps = ["Simulator", "Ingestion\n+ quarantine", "Warehouse\nPostGIS", "dbt\nmodels", "Checks\n+ ML", "This site\n+ dashboards"];
  const w = 150, gap = 22, h = 64;
  return (
    <svg className="tp-chart" viewBox={`0 0 ${steps.length * (w + gap) - gap} ${h + 44}`} role="img" aria-label="Data flows from the simulator through ingestion, the warehouse, dbt models and quality checks to this site and the dashboards. Airflow orchestrates every step.">
      <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--muted)" /></marker></defs>
      {steps.map((s, i) => {
        const x = i * (w + gap);
        const [a, b] = s.split("\n");
        return (
          <g key={s}>
            <rect x={x} y={0} width={w} height={h} rx={8} fill={i === steps.length - 1 ? "var(--accent-t)" : "var(--surface)"} stroke={i === steps.length - 1 ? "var(--accent)" : "var(--line)"} strokeWidth={1.4} />
            <text x={x + w / 2} y={b ? 28 : 37} textAnchor="middle" style={{ fontSize: 13, fontWeight: 600, fill: "var(--navy)", fontFamily: "var(--font-body)" }}>{a}</text>
            {b && <text x={x + w / 2} y={46} textAnchor="middle" style={{ fontSize: 11 }}>{b}</text>}
            {i < steps.length - 1 && <line x1={x + w + 2} x2={x + w + gap - 3} y1={h / 2} y2={h / 2} stroke="var(--muted)" strokeWidth={1.4} markerEnd="url(#arr)" />}
          </g>
        );
      })}
      <line x1={0} x2={steps.length * (w + gap) - gap} y1={h + 20} y2={h + 20} stroke="var(--line)" strokeDasharray="4 4" />
      <text x={0} y={h + 38}>Apache Airflow runs every step in order and stops when a gate fails.</text>
    </svg>
  );
}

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

      <section className="tp-section"><h2>Data flow</h2><div className="tp-card"><Flow /></div></section>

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
        <p className="tp-note">All data is synthetic. The simulator has no rush-hour pattern, so route differences are small by design.</p>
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
