import Link from "next/link";
import { readData, type Meta, type RoutesFile, type Ridership } from "@/lib-data";
import { HBars } from "@/components/charts";

const fmt = new Intl.NumberFormat("en-US");

const audiences = [
  { href: "/ridership", src: "real", title: "How many people ride, and is it coming back?", text: "Real CTA bus ridership since 2001: the pandemic drop and which routes have recovered.", cta: "See real ridership" },
  { href: "/map", src: "synthetic", title: "Where are the delays?", text: "Replay 40 hours of the fleet on a map. Slow stretches appear as they happen.", cta: "Open the live map" },
  { href: "/routes", src: "synthetic", title: "Which routes and buses need attention?", text: "Speed and slowdown for each route, plus the buses with the most sensor failures.", cta: "See routes and fleet" },
  { href: "/anomalies", src: "synthetic", title: "Which readings can I not trust?", text: "Every event the detector flagged, how well it works, and where it falls short.", cta: "Explore anomalies" },
  { href: "/quality", src: "synthetic", title: "Is the data complete and clean?", text: "Freshness, rejected records and the results of every automated check.", cta: "Check data quality" },
  { href: "/pipeline", src: "both", title: "How is this built?", text: "The architecture, the tools used, and the measured results, including the weak ones.", cta: "Read how it works" },
];

const srcLabel = { real: "Real CTA data", synthetic: "Synthetic fleet data", both: "Real + synthetic" } as const;
const pct = (n: number) => `${Math.round(n * 100)}%`;

export default async function Home() {
  const meta = await readData<Meta>("meta.json");
  const rid = await readData<Ridership>("ridership.json");
  const dayRatio = (k: string) => rid.day_type.find((d) => d.day_type === k)?.ratio ?? 0;
  const { routes } = await readData<RoutesFile>("routes.json");
  const rows = [...routes].sort((a, b) => a.typical_speed_mph - b.typical_speed_mph);

  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">For transit operations and planning teams</p>
        <h1>See where service is failing riders, and which data to trust.</h1>
        <p className="tp-lede">
          TransitPulse turns bus ridership, GPS and sensor data into answers for planners, analysts and maintenance
          leads. It shows its working too: every reading is validated, rejected records are counted, and the
          anomaly detector&apos;s misses are published next to its wins.
        </p>
      </header>

      <section className="tp-card tp-finding" aria-label="Headline finding">
        <p className="tp-eyebrow">Real CTA data · through {rid.data_through}</p>
        <h2>
          Chicago bus ridership is back to {pct(rid.median_recovery)} of 2019 on the typical route, but weekdays lag
          and weekends have recovered.
        </h2>
        <div className="tp-grid3">
          <div><b>{pct(dayRatio("weekday"))}</b><span>Weekday vs 2019</span></div>
          <div><b>{pct(dayRatio("saturday"))}</b><span>Saturday vs 2019</span></div>
          <div><b>{pct(dayRatio("sunday_holiday"))}</b><span>Sunday vs 2019</span></div>
        </div>
        <p className="tp-note">
          For a planner, that points to trimming weekday peak service and protecting weekend frequency.{" "}
          <Link href="/ridership">See route-by-route recovery →</Link>
        </p>
      </section>

      <section className="tp-section" aria-label="Start here">
        <h2>Start here: a three-minute tour</h2>
        <ol className="tp-steps">
          <li><Link href="/ridership">Is demand back?</Link><span>Real CTA ridership, by route and day type.</span></li>
          <li><Link href="/map">Where are the delays?</Link><span>Replay the simulated fleet and watch slow stretches form.</span></li>
          <li><Link href="/anomalies">Which readings can I trust?</Link><span>Flagged events and how accurate the detector is.</span></li>
        </ol>
      </section>

      <section className="tp-tiles" aria-label="Headline numbers">
        <div className="tp-tile"><b>{fmt.format(meta.events)}</b><span>readings from {meta.buses} buses</span></div>
        <div className="tp-tile"><b>{fmt.format(meta.flagged)}</b><span>flagged as anomalies</span></div>
        <div className="tp-tile"><b>{meta.model.f1.toFixed(3)}</b><span>detector F1 (precision {meta.model.precision.toFixed(2)}, recall {meta.model.recall.toFixed(2)})</span></div>
        <div className="tp-tile"><b>{fmt.format(meta.delay_zones)}</b><span>slow stretches found by the geospatial step</span></div>
      </section>

      <section className="tp-section">
        <h2>Explore by question</h2>
        <div className="tp-links">
          {audiences.map((a) => (
            <Link key={a.href} href={a.href} className="tp-link">
              <small className={`tp-src ${a.src}`}>{srcLabel[a.src as keyof typeof srcLabel]}</small><strong>{a.title}</strong><span>{a.text}</span><em>{a.cta} →</em>
            </Link>
          ))}
        </div>
      </section>

      <section className="tp-section">
        <h2>Typical speed by route, slowest first <small className="tp-src synthetic">Synthetic fleet data</small></h2>
        <p className="tp-note">Typical speed is the 75th percentile of a route&apos;s hourly average speed after removing flagged readings.</p>
        <div className="tp-card">
          <HBars items={rows.map((r) => ({ label: `Route ${r.route_id}`, value: r.typical_speed_mph }))} unit=" mph" />
        </div>
      </section>

      <footer className="tp-foot">{meta.data_note} Ridership: {rid.source} Snapshot built {new Date(meta.generated_at).toUTCString()}.</footer>
    </main>
  );
}
