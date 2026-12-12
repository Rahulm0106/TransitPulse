import type { Metadata } from "next";
import { readData, type Quality } from "@/lib-data";
import { HBars } from "@/components/charts";

export const metadata: Metadata = { title: "Data quality · TransitPulse" };

const REASONS: Record<string, string> = {
  schema_violation: "Missing or invalid fields",
  duplicate_bus_timestamp: "Duplicate reading for the same bus and time",
};

export default async function QualityPage() {
  const q = await readData<Quality>("quality.json");
  const s = q.snapshots[q.snapshots.length - 1];
  const rejectedPct = (s.glue_quarantine_count / (s.raw_row_count + s.glue_quarantine_count)) * 100;
  const tests = q.dbt.tests.filter((t) => t.kind === "test");
  const models = q.dbt.tests.filter((t) => t.kind === "model");
  const passed = tests.filter((t) => t.status === "pass").length;
  const checksOk = s.ge_last_run_success === true;

  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Data quality</p>
        <h1>Is the data complete and clean?</h1>
        <p className="tp-lede">
          Every batch is checked at three points: records are validated on arrival, dbt tests the models, and Great
          Expectations checks the warehouse tables.
        </p>
      </header>

      <section className="tp-tiles" aria-label="Pipeline health">
        <div className="tp-tile good"><b>{s.pipeline_freshness_minutes?.toFixed(1) ?? "–"} min</b><span>data age when this snapshot was taken (the site itself is a frozen snapshot)</span></div>
        <div className="tp-tile"><b>{s.raw_row_count.toLocaleString("en-US")}</b><span>readings in the warehouse</span></div>
        <div className={`tp-tile ${rejectedPct > 5 ? "bad" : "good"}`}><b>{rejectedPct.toFixed(1)}%</b><span>rejected on arrival ({s.glue_quarantine_count} records). The alert threshold is 5%.</span></div>
        <div className={`tp-tile ${checksOk ? "good" : "bad"}`}><b>{checksOk ? "Passed" : "Failed"}</b><span>Great Expectations checks ({s.ge_validation_failure_count ?? 0} failures)</span></div>
      </section>

      <section className="tp-grid2">
        <div className="tp-card">
          <h2>Why records were rejected</h2>
          <p className="tp-note" style={{ margin: "4px 0 14px" }}>Rejected records are kept in a quarantine area, not deleted.</p>
          <HBars items={Object.entries(q.quarantine_reasons).map(([k, v]) => ({ label: REASONS[k] ?? k, value: v }))} />
          <p className="tp-note" style={{ marginTop: 16 }}>Share of loaded readings with a missing GPS position: {s.pct_missing_gps_events.toFixed(2)}%.</p>
        </div>
        <div className="tp-card">
          <h2>dbt build</h2>
          <p className="tp-note" style={{ margin: "4px 0 14px" }}>Models are rebuilt from the raw table, then every test runs.</p>
          <p style={{ margin: 0 }}><span className="tp-pill good">{models.length} models built</span>{" "}<span className={`tp-pill ${passed === tests.length ? "good" : "bad"}`}>{passed} of {tests.length} tests passed</span></p>
          <details style={{ marginTop: 14 }}>
            <summary style={{ cursor: "pointer", color: "var(--accent)", fontWeight: 600 }}>Show all tests</summary>
            <ul style={{ margin: "10px 0 0", paddingLeft: 18, fontSize: "0.82rem", color: "var(--muted)", fontFamily: "var(--font-mono), monospace" }}>
              {tests.map((t) => <li key={t.id}>{t.id}</li>)}
            </ul>
          </details>
        </div>
      </section>

      <section className="tp-section">
        <h2>Checks run on each batch</h2>
        <div className="tp-tablewrap">
          <table className="tp-table">
            <thead><tr><th>Stage</th><th>What it checks</th><th>Outcome on a bad batch</th></tr></thead>
            <tbody>
              <tr><td>Ingestion</td><td>Required fields, valid ranges, duplicate readings.</td><td>Bad records go to quarantine. An alert fires above 5%.</td></tr>
              <tr><td>dbt tests</td><td>Not-null, unique and accepted values on every model.</td><td>The pipeline run fails.</td></tr>
              <tr><td>Great Expectations</td><td>13 checks on the warehouse, split into critical and warning.</td><td>Only critical failures stop the run.</td></tr>
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
