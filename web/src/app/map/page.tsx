import type { Metadata } from "next";
import LiveMap from "@/components/LiveMap";

export const metadata: Metadata = { title: "Live map · TransitPulse" };

export default function MapPage() {
  return (
    <main className="tp-page">
      <header>
        <p className="tp-eyebrow">Replay of 40 simulated hours · real CTA routes</p>
        <h1>Live map</h1>
        <p className="tp-lede">
          Fifty simulated buses run ten major real CTA routes, nine of the busiest plus King Drive, shown on the routes&apos; actual paths. Press play to
          replay the day. Slow stretches appear as they happen, and events the anomaly detector flagged flash red.
        </p>
      </header>
      <LiveMap />
    </main>
  );
}
