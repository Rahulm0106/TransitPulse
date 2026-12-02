import type { Metadata } from "next";
import LiveMap from "@/components/LiveMap";

export const metadata: Metadata = { title: "Live map · TransitPulse" };

export default function MapPage() {
  return (
    <main className="tp-page">
      <header>
        <p className="tp-eyebrow">Replay of 40 simulated hours</p>
        <h1>Live map</h1>
        <p className="tp-lede">
          Fifty buses run ten loop routes through Chicago. Press play to replay the day. Slow stretches the geospatial
          step found appear as they happen, and events the anomaly detector flagged flash red.
        </p>
      </header>
      <LiveMap />
    </main>
  );
}
