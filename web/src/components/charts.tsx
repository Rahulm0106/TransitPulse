import type { ReactNode } from "react";

export function HBars({ items, max, unit = "" }: { items: { label: string; value: number; note?: string }[]; max?: number; unit?: string }) {
  const top = max ?? Math.max(...items.map((i) => i.value), 1);
  return (
    <ul className="tp-bars">
      {items.map((i) => (
        <li key={i.label}>
          <span>{i.label}{i.note ? <small style={{ color: "var(--muted)" }}> · {i.note}</small> : null}</span>
          <div className="tp-track"><i style={{ width: `${Math.max(0, (i.value / top) * 100)}%` }} /></div>
          <span className="v">{i.value.toLocaleString("en-US", { maximumFractionDigits: 3 })}{unit}</span>
        </li>
      ))}
    </ul>
  );
}

type Pt = { label: string; y: number | null };

export function LineChart({ data, typical: refLine, yTitle, tick = 8, color = "var(--accent)" }: { data: Pt[]; typical?: number; yTitle: string; tick?: number; color?: string }) {
  const W = 720, H = 250, L = 72, R = 12, T = 24, B = 34;
  const ys = data.map((d) => d.y).filter((y): y is number => y !== null);
  if (ys.length === 0) return null;
  const lo = Math.floor(Math.min(...ys, refLine ?? Infinity) - 1), hi = Math.ceil(Math.max(...ys, refLine ?? -Infinity) + 1);
  const x = (i: number) => L + (i / Math.max(1, data.length - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const path = data.map((d, i) => (d.y === null ? null : `${x(i).toFixed(1)},${y(d.y).toFixed(1)}`)).filter(Boolean).join(" ");
  const ticks = Array.from({ length: 5 }, (_, k) => lo + ((hi - lo) * k) / 4);
  return (
    <svg className="tp-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={yTitle}>
      {ticks.map((t) => (
        <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--line)" /><text x={L - 8} y={y(t) + 4} textAnchor="end">{Math.round(t).toLocaleString("en-US")}</text></g>
      ))}
      {refLine !== undefined && (
        <g><line x1={L} x2={W - R} y1={y(refLine)} y2={y(refLine)} stroke="var(--warn)" strokeDasharray="5 4" /><text x={W - R} y={y(refLine) - 5} textAnchor="end" style={{ fill: "var(--warn)" }}>typical {refLine.toFixed(1)}</text></g>
      )}
      <polyline points={path} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" />
      {data.map((d, i) => (i % tick === 0 ? <text key={i} x={x(i)} y={H - 12} textAnchor="middle">{d.label}</text> : null))}
      <text x={L} y={10} style={{ fontSize: 10 }}>{yTitle}</text>
    </svg>
  );
}

export function BarChart({ data, yTitle, tick = 8, color = "var(--bad)", fmt = (v: number) => String(v) }: { data: { label: string; y: number; title?: string }[]; yTitle: string; tick?: number; color?: string; fmt?: (v: number) => string }) {
  const W = 720, H = 170, L = 52, R = 12, T = 24, B = 30;
  const hi = Math.max(...data.map((d) => d.y), 1);
  const bw = (W - L - R) / data.length;
  return (
    <svg className="tp-chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={yTitle}>
      <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke="var(--line)" />
      <text x={L - 8} y={T + 4} textAnchor="end">{fmt(hi)}</text><text x={L - 8} y={H - B + 4} textAnchor="end">0</text>
      {data.map((d, i) => {
        const h = (d.y / hi) * (H - T - B);
        return (
          <g key={i}>
            <rect x={L + i * bw + 1} y={H - B - h} width={Math.max(1, bw - 2)} height={h} fill={color} opacity={0.85}><title>{d.title ?? `${d.label}: ${fmt(d.y)}`}</title></rect>
            {i % tick === 0 ? <text x={L + i * bw + bw / 2} y={H - 10} textAnchor="middle">{d.label}</text> : null}
          </g>
        );
      })}
      <text x={L} y={10} style={{ fontSize: 10 }}>{yTitle}</text>
    </svg>
  );
}

export function Card({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <div className="tp-card">
      <h3>{title}</h3>
      {note ? <p className="tp-note" style={{ margin: "4px 0 14px" }}>{note}</p> : <div style={{ height: 12 }} />}
      {children}
    </div>
  );
}
