import RouteBadge from "@/components/RouteBadge";
import type { Metadata } from "next";
import { readData, type Ridership } from "@/lib-data";
import { BarChart, Card, HBars, LineChart } from "@/components/charts";

export const metadata: Metadata = { title: "Ridership · TransitPulse" };

const DAY_LABEL: Record<string, string> = { weekday: "Weekdays", saturday: "Saturdays", sunday_holiday: "Sundays and holidays" };
const pct = (v: number) => `${(v * 100).toFixed(0)}%`;
const k = (v: number | null) => (v === null ? "–" : Math.round(v).toLocaleString("en-US"));

export default async function RidershipPage() {
  const d = await readData<Ridership>("ridership.json");
  const a = Object.fromEntries(d.annual.map((y) => [y.year, y]));
  const latest = d.annual[d.annual.length - 1];
  const low = d.annual.filter((y) => y.year >= 2019).reduce((m, y) => (y.avg_rides_per_month < m.avg_rides_per_month ? y : m));
  const perMonthRatio = a[2025].avg_rides_per_month / a[2019].avg_rides_per_month;
  const big = d.routes.filter((r) => r.status === "operating" && (r.weekday_2019 ?? 0) >= 3000 && r.recovery_ratio !== null);
  const slow = [...big].sort((x, y) => x.recovery_ratio! - y.recovery_ratio!).slice(0, 8);
  const strong = [...big].sort((x, y) => y.recovery_ratio! - x.recovery_ratio!).slice(0, 8);
  const monthly = d.monthly.filter((m) => m.weekday !== undefined);

  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Real data · CTA bus ridership</p>
        <h1>How far has Chicago bus ridership come back?</h1>
        <p className="tp-lede">
          Daily boardings for every CTA bus route, 2001 to {d.data_through}. {d.rows.toLocaleString("en-US")} rows
          go through the same kind of ingest, validate, model and test pipeline as the simulated fleet. This page shows what the data says.
        </p>
      </header>

      <section className="tp-tiles" aria-label="Headline numbers">
        <div className="tp-tile"><b>{(a[2019].total_rides / 1e6).toFixed(0)}M</b><span>rides in 2019, the last normal year</span></div>
        <div className="tp-tile bad"><b>{(low.total_rides / 1e6).toFixed(0)}M</b><span>rides in {low.year}, the low point</span></div>
        <div className="tp-tile good"><b>{pct(perMonthRatio)}</b><span>of 2019 level in 2025 ({(a[2025].total_rides / 1e6).toFixed(0)}M rides)</span></div>
        <div className="tp-tile"><b>{pct(d.median_recovery)}</b><span>median route weekday riders vs 2019. Only {pct(d.share_above_2019)} of routes are at or above 2019.</span></div>
      </section>

      <section className="tp-section">
        <h2>The shape of the recovery</h2>
        <div className="tp-grid2">
          <Card title="Rides per year (millions)" note={`${latest.year} has ${latest.months_of_data} months of data and is shown as a monthly average scaled to a year.`}>
            <BarChart
              data={d.annual.filter((y) => y.year >= 2015).map((y) => ({
                label: String(y.year), y: Math.round((y.avg_rides_per_month * 12) / 1e6),
                title: `${y.year}: ${(y.total_rides / 1e6).toFixed(0)}M rides in ${y.months_of_data} months`,
              }))}
              yTitle="Millions of rides per year" tick={1} color="var(--accent)" fmt={(v) => `${v}M`}
            />
          </Card>
          <Card title="Recovery by day of the week" note={`Compares the last 12 months with 2019, using the ${d.operating_routes} routes that ran in both periods.`}>
            <HBars
              max={1.1}
              items={d.day_type.map((x) => ({ label: DAY_LABEL[x.day_type] ?? x.day_type, value: x.ratio, note: `${Math.round(x.latest).toLocaleString("en-US")} vs ${Math.round(x.y2019).toLocaleString("en-US")} a day` }))}
            />
            <p className="tp-note" style={{ marginTop: 16 }}>
              Weekend riding is back to normal. Weekday riding is not. That fits fewer commuters, since people who work from home
              part of the week still ride on weekends.
            </p>
          </Card>
        </div>
      </section>

      <section className="tp-section">
        <h2>Weekday riders, month by month</h2>
        <Card title="Average rides per weekday, same routes throughout" note="Ridership dips in winter and mid-summer and peaks in September and October. The deepest point is April 2020.">
          <LineChart data={monthly.map((m) => ({ label: m.month, y: m.weekday ?? null }))} yTitle="Rides per weekday (all operating routes)" tick={12} />
        </Card>
      </section>

      <section className="tp-section">
        <h2>Which busy routes recovered, and which did not</h2>
        <p className="tp-lede" style={{ maxWidth: 760 }}>
          Routes that carried at least 3,000 weekday riders in 2019. The ratio is the latest 12 months divided by 2019. A low ratio can
          mean riders left, or that service changed, so use it to ask questions rather than to answer them.
        </p>
        <div className="tp-grid2">
          {[{ t: "Furthest from 2019", rows: slow }, { t: "Strongest recovery", rows: strong }].map((g) => (
            <div className="tp-card" key={g.t}>
              <h3>{g.t}</h3>
              <div className="tp-tablewrap" style={{ marginTop: 10 }}>
              <table className="tp-table">
                <thead><tr><th>Route</th><th>2019 weekday</th><th>Latest 12 months</th><th>Ratio</th></tr></thead>
                <tbody>
                  {g.rows.map((r) => (
                    <tr key={r.route_id}><td><RouteBadge id={r.route_id} /></td><td>{k(r.weekday_2019)}</td><td>{k(r.weekday_latest_12m)}</td><td>{pct(r.recovery_ratio!)}</td></tr>
                  ))}
                </tbody>
              </table>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="tp-section">
        <h2>How this was built and checked</h2>
        <ul className="tp-note" style={{ lineHeight: 1.7, maxWidth: 820 }}>
          <li>Pulled from the City of Chicago open data API in pages, validated row by row (dates, day types, no negative rides), with rejects quarantined. None were rejected in this run.</li>
          <li>Loaded with an idempotent upsert on route and date, so re-running never creates duplicates.</li>
          <li>Modelled in dbt into monthly, yearly and per-route recovery tables, with tests including a check that monthly totals add up exactly to the daily data.</li>
          <li>Routes are classified before comparing: {d.status_counts.retired_before_2019 ?? 0} retired before 2019, {d.status_counts.discontinued_since_2019 ?? 0} discontinued since,
            {" "}{d.status_counts.new_since_2019 ?? 0} new, {d.status_counts.other ?? 0} seasonal or irregular. Only the {d.operating_routes} routes that ran in both periods are compared, so closed routes are not mistaken for lost riders.</li>
        </ul>
        <p className="tp-note" style={{ maxWidth: 820 }}>
          Limits: this is boardings per route per day, so it cannot show why riders left. Route numbers can be re-used or re-drawn
          over time. 2026 has 9 months of data.
        </p>
        <p className="tp-note" style={{ maxWidth: 820 }}>{d.source} Ridership figures are the agency&apos;s counts as published; analysis and charts are my own.</p>
      </section>
    </main>
  );
}
