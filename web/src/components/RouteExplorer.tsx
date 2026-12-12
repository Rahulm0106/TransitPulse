"use client";

import { useMemo, useState } from "react";
import { BarChart, LineChart } from "@/components/charts";
import type { RoutesFile } from "@/lib-data";

function hourLabel(iso: string) {
  const d = new Date(iso);
  return `${d.toLocaleString("en-US", { month: "short", day: "numeric", timeZone: "UTC" })} ${String(d.getUTCHours()).padStart(2, "0")}:00`;
}

export default function RouteExplorer({ routes }: { routes: RoutesFile["routes"] }) {
  const [id, setId] = useState(routes[0]?.route_id ?? "");
  const r = useMemo(() => routes.find((x) => x.route_id === id) ?? routes[0], [routes, id]);
  if (!r) return null;
  const hours = r.hourly.filter((h) => h.events >= 20);
  return (
    <div className="tp-card">
      <div className="tp-controls" style={{ marginBottom: 16 }}>
        <div className="tp-field">
          <label htmlFor="route-pick">Route</label>
          <select id="route-pick" value={id} onChange={(e) => setId(e.target.value)}>
            {routes.map((x) => <option key={x.route_id} value={x.route_id}>{x.route_id}{x.name ? ` · ${x.name}` : ""}</option>)}
          </select>
        </div>
        <p className="tp-note" style={{ margin: 0 }}>Typical speed {r.typical_speed_mph.toFixed(1)} mph. Average hour runs {(r.avg_slowdown_pct * 100).toFixed(1)}% below it.</p>
      </div>
      <LineChart data={hours.map((h) => ({ label: hourLabel(h.hour), y: h.avg_speed_clean }))} typical={r.typical_speed_mph} yTitle="Average speed (mph), flagged readings removed" tick={6} />
      <div style={{ height: 16 }} />
      <BarChart data={hours.map((h) => ({ label: hourLabel(h.hour), y: h.flagged }))} yTitle="Readings flagged as anomalies, per hour" tick={6} color="var(--warn)" />
    </div>
  );
}
