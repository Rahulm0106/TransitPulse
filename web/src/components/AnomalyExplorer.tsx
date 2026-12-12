"use client";

import RouteBadge from "@/components/RouteBadge";
import { useEffect, useMemo, useState } from "react";
import { BarChart, HBars } from "@/components/charts";
import type { AnomaliesFile } from "@/lib-data";

const TYPES: Record<string, { name: string; what: string }> = {
  gps_jump: { name: "GPS jump", what: "Position teleports to a random spot in the city." },
  impossible_speed: { name: "Impossible speed", what: "Reported speed of 90–250 mph." },
  sensor_dropout: { name: "Sensor dropout", what: "The sensor reports a failed status." },
  stale_timestamp: { name: "Stale timestamp", what: "The device reports a clock 10–60 minutes behind." },
};
const PAGE = 25;

export default function AnomalyExplorer() {
  const [data, setData] = useState<AnomaliesFile | null>(null);
  const [error, setError] = useState(false);
  const [route, setRoute] = useState("all");
  const [outcome, setOutcome] = useState("all");
  const [type, setType] = useState("all");
  const [shown, setShown] = useState(PAGE);

  useEffect(() => {
    fetch("/data/anomalies.json").then((r) => r.json()).then(setData).catch(() => setError(true));
  }, []);

  const rows = useMemo(() => {
    if (!data) return [];
    return data.flagged.filter((a) => {
      if (route !== "all" && a.route_id !== route) return false;
      if (outcome === "real" && !a.is_true_anomaly) return false;
      if (outcome === "false" && a.is_true_anomaly) return false;
      if (type !== "all" && a.true_anomaly_type !== type) return false;
      return true;
    });
  }, [data, route, outcome, type]);

  if (error) return <p role="alert">The anomaly data could not be loaded.</p>;
  if (!data) return <p className="tp-note">Loading anomaly data…</p>;

  const m = data.evaluation.metrics;
  const routesList = Array.from(new Set(data.flagged.map((a) => a.route_id))).sort();
  const share = data.histogram.filter((b) => b.normal + b.anomaly >= 10).map((b) => ({
    label: b.lo.toFixed(2), y: (b.anomaly / (b.normal + b.anomaly)) * 100,
    title: `Score ${b.lo.toFixed(2)}–${b.hi.toFixed(2)}: ${b.anomaly} of ${b.normal + b.anomaly} events were real anomalies`,
  }));
  const reset = () => setShown(PAGE);

  return (
    <>
      <section className="tp-tiles" aria-label="Detector results">
        <div className="tp-tile"><b>{m.f1.toFixed(3)}</b><span>F1 score</span></div>
        <div className="tp-tile"><b>{(m.precision * 100).toFixed(0)}%</b><span>of flagged readings were real anomalies ({m.true_positives.toLocaleString("en-US")} of {(m.true_positives + m.false_positives).toLocaleString("en-US")})</span></div>
        <div className="tp-tile"><b>{(m.recall * 100).toFixed(0)}%</b><span>of real anomalies were caught ({m.true_positives.toLocaleString("en-US")} of {data.evaluation.true_anomaly_count.toLocaleString("en-US")})</span></div>
        <div className="tp-tile warn"><b>{m.false_negatives.toLocaleString("en-US")}</b><span>real anomalies missed</span></div>
      </section>

      <section className="tp-grid2">
        <div className="tp-card">
          <h2>Catch rate by anomaly type</h2>
          <p className="tp-note" style={{ margin: "4px 0 14px" }}>Stale timestamps are the known weak spot: their speed and position look normal.</p>
          <HBars max={1} items={Object.entries(data.evaluation.recall_by_anomaly_type).map(([k, v]) => ({ label: TYPES[k]?.name ?? k, value: v, note: undefined }))} />
          <ul style={{ margin: "16px 0 0", paddingLeft: 18, color: "var(--muted)", fontSize: "0.85rem" }}>
            {Object.values(TYPES).map((t) => <li key={t.name}><b style={{ color: "var(--ink)" }}>{t.name}:</b> {t.what}</li>)}
          </ul>
        </div>
        <div className="tp-card">
          <h2>Does a higher score mean a real anomaly?</h2>
          <p className="tp-note" style={{ margin: "4px 0 14px" }}>Share of readings that were real anomalies, by detector score. Higher scores should mean higher bars.</p>
          <BarChart data={share} yTitle="Real anomalies (%)" tick={3} color="var(--accent)" fmt={(v) => `${Math.round(v)}%`} />
        </div>
      </section>

      <section className="tp-section">
        <h2>Flagged readings</h2>
        <p className="tp-note">Sorted by detector score, highest first. A false alarm is a normal reading the detector flagged by mistake.</p>
        <div className="tp-controls">
          <div className="tp-field"><label htmlFor="f-route">Route</label>
            <select id="f-route" value={route} onChange={(e) => { setRoute(e.target.value); reset(); }}>
              <option value="all">All routes</option>{routesList.map((r) => <option key={r} value={r}>Route {r}</option>)}
            </select></div>
          <div className="tp-field"><label htmlFor="f-outcome">Outcome</label>
            <select id="f-outcome" value={outcome} onChange={(e) => { setOutcome(e.target.value); reset(); }}>
              <option value="all">All</option><option value="real">Real anomalies</option><option value="false">False alarms</option>
            </select></div>
          <div className="tp-field"><label htmlFor="f-type">Type</label>
            <select id="f-type" value={type} onChange={(e) => { setType(e.target.value); reset(); }}>
              <option value="all">All types</option>{Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}
            </select></div>
          <p className="tp-note" style={{ margin: 0 }}>{rows.length.toLocaleString("en-US")} readings</p>
        </div>
        <div className="tp-tablewrap">
          <table className="tp-table">
            <thead><tr><th>Time (UTC)</th><th>Bus</th><th>Route</th><th className="num">Speed</th><th className="num">Implied speed</th><th className="num">Score</th><th>Outcome</th></tr></thead>
            <tbody>
              {rows.slice(0, shown).map((a) => (
                <tr key={`${a.bus_id}-${a.timestamp}`}>
                  <td style={{ fontWeight: 400, color: "var(--ink)", whiteSpace: "nowrap" }}>{a.timestamp.slice(0, 16).replace("T", " ")}</td>
                  <td>{a.bus_id}</td><td><RouteBadge id={a.route_id} /></td>
                  <td className="num">{a.speed_mph === null ? "–" : `${Math.round(a.speed_mph)} mph`}</td>
                  <td className="num">{a.implied_speed_mph === null ? "–" : `${Math.round(a.implied_speed_mph).toLocaleString("en-US")} mph`}</td>
                  <td className="num">{a.anomaly_score.toFixed(3)}</td>
                  <td>{a.is_true_anomaly ? <span className="tp-pill good">{TYPES[a.true_anomaly_type ?? ""]?.name ?? "Real anomaly"}</span> : <span className="tp-pill warn">False alarm</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {shown < rows.length && <div><button type="button" className="tp-btn ghost" onClick={() => setShown((n) => n + PAGE)}>Show 25 more</button></div>}
      </section>
    </>
  );
}
