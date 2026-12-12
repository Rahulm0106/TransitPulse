import type { Metadata } from "next";
import { readData, type RoutesFile, type Vehicle } from "@/lib-data";
import RouteExplorer from "@/components/RouteExplorer";
import RouteBadge from "@/components/RouteBadge";

export const metadata: Metadata = { title: "Routes & fleet · TransitPulse" };

export default async function RoutesPage() {
  const { routes } = await readData<RoutesFile>("routes.json");
  const { vehicles } = await readData<{ vehicles: Vehicle[] }>("vehicles.json");
  const rows = [...routes].sort((a, b) => b.avg_slowdown_pct - a.avg_slowdown_pct).map((r) => ({
    ...r, flagged: r.hourly.reduce((a, h) => a + h.flagged, 0), events: r.hourly.reduce((a, h) => a + h.events, 0),
  }));
  const worst = vehicles.slice(0, 10);
  const names = new Map(routes.map((r) => [r.route_id, r.name]));
  const level = (rate: number) => (rate >= 0.02 ? "bad" : rate >= 0.012 ? "warn" : "good");

  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Operations · real routes, simulated buses</p>
        <h1>Routes &amp; fleet</h1>
        <p className="tp-lede">Which routes run below their usual speed, and which buses have unreliable sensors.</p>
      </header>

      <section className="tp-section">
        <h2>Route performance</h2>
        <p className="tp-note">
          Routes are the real CTA routes. Buses and speeds are simulated: slowdown compares an average hour with the
          route&apos;s own typical speed, and the simulator has no rush-hour congestion, so differences are small.
        </p>
        <div className="tp-tablewrap">
          <table className="tp-table">
            <thead><tr><th>Route</th><th className="num">Typical speed</th><th className="num">Average slowdown</th><th className="num">Readings</th><th className="num">Flagged</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.route_id}>
                  <td><RouteBadge id={r.route_id} name={r.name} /></td>
                  <td className="num">{r.typical_speed_mph.toFixed(1)} mph</td>
                  <td className="num">{(r.avg_slowdown_pct * 100).toFixed(1)}%</td>
                  <td className="num">{r.events.toLocaleString("en-US")}</td>
                  <td className="num">{r.flagged.toLocaleString("en-US")} <span style={{ color: "var(--muted)" }}>({((r.flagged / r.events) * 100).toFixed(1)}%)</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="tp-section">
        <h2>Hour by hour</h2>
        <RouteExplorer routes={routes} />
      </section>

      <section className="tp-section">
        <h2>Buses with the most sensor failures</h2>
        <p className="tp-note">Failure rate is the share of a bus&apos;s readings reporting a failed sensor. Downtime is an estimate from those gaps.</p>
        <div className="tp-tablewrap">
          <table className="tp-table">
            <thead><tr><th>Bus</th><th>Route</th><th className="num">Failure rate</th><th className="num">Failed readings</th><th className="num">Est. downtime</th></tr></thead>
            <tbody>
              {worst.map((v) => (
                <tr key={v.bus_id}>
                  <td>{v.bus_id}</td><td><RouteBadge id={v.route_id} name={names.get(v.route_id)} /></td>
                  <td className="num"><span className={`tp-pill ${level(v.sensor_failure_rate)}`}>{(v.sensor_failure_rate * 100).toFixed(1)}%</span></td>
                  <td className="num">{v.total_failed_count} of {v.total_event_count.toLocaleString("en-US")}</td>
                  <td className="num">{Math.round(v.total_estimated_downtime_minutes)} min</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
