import type { Metadata } from "next";
import AnomalyExplorer from "@/components/AnomalyExplorer";

export const metadata: Metadata = { title: "Anomalies · TransitPulse" };

export default function AnomaliesPage() {
  return (
    <main className="tp-page">
      <header className="tp-head">
        <p className="tp-eyebrow">Anomaly detection</p>
        <h1>Which readings can&apos;t be trusted?</h1>
        <p className="tp-lede">
          An Isolation Forest scores every reading for how unusual its speed, position jump and timing are. Because the
          simulator records which readings it corrupted, the detector can be graded exactly.
        </p>
      </header>
      <AnomalyExplorer />
    </main>
  );
}
