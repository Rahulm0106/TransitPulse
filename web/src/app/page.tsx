import Link from "next/link";
import { readData, type Meta, type RoutesFile } from "@/lib-data";
import { HBars } from "@/components/charts";

const fmt = new Intl.NumberFormat("en-US");

const audiences = [
  { href: "/ridership", title: "How many people ride, and is it coming back?", text: "Real CTA bus ridership since 2001: the pandemic drop and which routes have recovered.", cta: "See real ridership" },
  { href: "/map", title: "Where are the delays?", text: "Replay 40 hours of the fleet on a map. Slow stretches appear as they happen.", cta: "Open the live map" },
  { href: "/routes", title: "Which routes and buses need attention?", text: "Speed and slowdown for each route, plus the buses with the most sensor failures.", cta: "See routes and fleet" },
  { href: "/anomalies", title: "Which readings can I not trust?", text: "Every event the detector flagged, how well it works, and where it falls short.", cta: "Explore anomalies" },
  { href: "/quality", title: "Is the data complete and clean?", text: "Freshness, rejected records and the results of every automated check.", cta: "Check data quality" },
  { href: "/pipeline", title: "How is this built?", text: "The architecture, the tools used, and the measured results, including the weak ones.", cta: "Read how it works" },
];

export default async function Home() {
  const meta = await readData<Meta>("meta.json");
  const { routes } = await readData<RoutesFile>("routes.json");
  const rows = [...routes].sort((a, b) => a.typical_speed_mph - b.typical_speed_mph);

  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Fleet analytics platform · synthetic data</p>
        <h1>TransitPulse</h1>
        <p className="tp-lede">
          A simulated Chicago bus fleet sends GPS and sensor readings through ingestion, validation, dbt models and an
          anomaly detector. This site shows what the pipeline produced and how far it can be trusted.
        </p>
      </header>

      <section className="tp-tiles" aria-label="Headline numbers">
        <div className="tp-tile"><b>{fmt.format(meta.events)}</b><span>readings from {meta.buses} buses</span></div>
        <div className="tp-tile"><b>{fmt.format(meta.flagged)}</b><span>flagged as anomalies</span></div>
        <div className="tp-tile"><b>{meta.model.f1.toFixed(3)}</b><span>detector F1 (precision {meta.model.precision.toFixed(2)}, recall {meta.model.recall.toFixed(2)})</span></div>
        <div className="tp-tile"><b>{fmt.format(meta.delay_zones)}</b><span>slow stretches found by the geospatial step</span></div>
      </section>

      <section className="tp-section">
        <h2>What do you need to know?</h2>
        <div className="tp-links">
          {audiences.map((a) => (
            <Link key={a.href} href={a.href} className="tp-link">
              <strong>{a.title}</strong><span>{a.text}</span><em>{a.cta} →</em>
            </Link>
          ))}
        </div>
      </section>

      <section className="tp-section">
        <h2>Typical speed by route, slowest first</h2>
        <p className="tp-note">Typical speed is the 75th percentile of a route&apos;s hourly average speed after removing flagged readings.</p>
        <div className="tp-card">
          <HBars items={rows.map((r) => ({ label: `Route ${r.route_id}`, value: r.typical_speed_mph }))} unit=" mph" />
        </div>
      </section>

      <footer className="tp-foot">{meta.data_note} Snapshot built {new Date(meta.generated_at).toUTCString()}.</footer>
    </main>
  );
}
