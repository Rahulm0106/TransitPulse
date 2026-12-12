import Link from "next/link";
import RouteBadge from "@/components/RouteBadge";
import { readData, type Meta, type RoutesFile, type Ridership } from "@/lib-data";

const fmt = new Intl.NumberFormat("en-US");
const pct = (n: number) => `${Math.round(n * 100)}%`;

const roles = [
  { who: "Service planner", ask: "Which routes lost riders, and on which days?", href: "/ridership", cta: "Ridership recovery" },
  { who: "Operations controller", ask: "Where do buses slow down, and when?", href: "/map", cta: "Live map" },
  { who: "Fleet maintenance", ask: "Which buses have unreliable sensors?", href: "/routes", cta: "Routes & fleet" },
  { who: "Data lead", ask: "Can I trust these numbers, and what was rejected?", href: "/quality", cta: "Data quality" },
];

export default async function Home() {
  const meta = await readData<Meta>("meta.json");
  const rid = await readData<Ridership>("ridership.json");
  const { routes } = await readData<RoutesFile>("routes.json");
  const day = (k: string) => rid.day_type.find((d) => d.day_type === k)?.ratio ?? 0;
  const byRoute = new Map(rid.routes.map((r) => [r.route_id, r]));

  const rows = routes
    .map((r) => ({ r, rid: byRoute.get(r.route_id), flagged: r.hourly.reduce((a, h) => a + h.flagged, 0), events: r.hourly.reduce((a, h) => a + h.events, 0) }))
    .sort((a, b) => (a.rid?.recovery_ratio ?? 9) - (b.rid?.recovery_ratio ?? 9));

  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Service briefing · CTA ridership through {rid.data_through}</p>
        <h1>Where service is lagging, and which numbers to trust.</h1>
        <p className="tp-lede">
          Built for transit planners, controllers and maintenance teams. Real CTA ridership and route data sit beside a
          simulated fleet, so every check, flag and rejected record can be shown working end to end.
        </p>
      </header>

      <section className="tp-brief" aria-label="Headline finding">
        <div className="lead">
          <span className="tp-src real">Real CTA data</span>
          <h2>Weekday ridership is at {pct(day("weekday"))} of 2019. Weekends are back.</h2>
          <p className="tp-note">
            The typical route carries {pct(rid.median_recovery)} of its 2019 weekday riders. That points to trimming
            weekday peak service and protecting weekend frequency.{" "}
            <Link href="/ridership">See every route →</Link>
          </p>
        </div>
        <div className="tp-days">
          <div><span>Weekday vs 2019</span><b>{pct(day("weekday"))}</b></div>
          <div><span>Saturday vs 2019</span><b>{pct(day("saturday"))}</b></div>
          <div><span>Sunday &amp; holiday vs 2019</span><b>{pct(day("sunday_holiday"))}</b></div>
        </div>
      </section>

      <section className="tp-section">
        <h2>Route scorecard: ten major CTA routes</h2>
        <p className="tp-note">
          Ridership is real. Speed, slowdown and flags come from the simulated buses running on each route&apos;s real
          path. Lowest recovery first.
        </p>
        <p className="tp-swipe">Swipe the table sideways for all columns →</p>
        <div className="tp-tablewrap">
          <table className="tp-table">
            <thead>
              <tr className="group">
                <th />
                <th className="realg num" colSpan={2}>Real · CTA ridership</th>
                <th className="num sep" colSpan={3}>Simulated · fleet on this route</th>
              </tr>
              <tr>
                <th>Route</th>
                <th className="num">Weekday riders, 2019</th>
                <th className="num">Recovery vs 2019</th>
                <th className="num sep">Typical speed</th>
                <th className="num">Slowdown</th>
                <th className="num">Flagged readings</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ r, rid: x, flagged, events }) => (
                <tr key={r.route_id}>
                  <td><RouteBadge id={r.route_id} name={r.name} /></td>
                  <td className="num">{x?.weekday_2019 ? fmt.format(Math.round(x.weekday_2019)) : "–"}</td>
                  <td className="num">
                    {x?.recovery_ratio != null ? (
                      <><i className={`tp-bar ${x.recovery_ratio < 0.75 ? "low" : ""}`} style={{ width: `${Math.round(x.recovery_ratio * 70)}px` }} />{pct(x.recovery_ratio)}</>
                    ) : "–"}
                  </td>
                  <td className="num sep">{r.typical_speed_mph.toFixed(1)} mph</td>
                  <td className="num">{(r.avg_slowdown_pct * 100).toFixed(1)}%</td>
                  <td className="num">{((flagged / events) * 100).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="tp-section">
        <h2>Pipeline status <span className="tp-src synthetic">Simulated fleet</span></h2>
        <div className="tp-tiles" aria-label="Pipeline numbers">
          <div className="tp-tile"><b>{fmt.format(meta.events)}</b><span>readings from {meta.buses} buses, validated</span></div>
          <div className="tp-tile"><b>{fmt.format(meta.flagged)}</b><span>flagged as unreliable</span></div>
          <div className="tp-tile warn"><b>{meta.model.f1.toFixed(3)}</b><span>detector F1 (precision {meta.model.precision.toFixed(2)}, recall {meta.model.recall.toFixed(2)})</span></div>
          <div className="tp-tile"><b>{fmt.format(meta.delay_zones)}</b><span>slow stretches found</span></div>
        </div>
      </section>

      <section className="tp-section">
        <h2>Start from your job</h2>
        <ul className="tp-roles">
          {roles.map((r) => (
            <li key={r.who}><span className="who">{r.who}</span><span className="ask">{r.ask}</span><Link href={r.href}>{r.cta} →</Link></li>
          ))}
        </ul>
      </section>

      <footer className="tp-foot">{meta.data_note} Route lines: {meta.geometry_source ?? "City of Chicago Data Portal"}. Ridership: {rid.source} Snapshot built {new Date(meta.generated_at).toUTCString()}.</footer>
    </main>
  );
}
