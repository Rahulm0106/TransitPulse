"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { GeoJsonLayer, PathLayer, ScatterplotLayer } from "@deck.gl/layers";
import styles from "./LiveMap.module.css";

type Replay = {
  start: string; buses: string[]; routes: string[];
  t: number[]; bus: number[]; route: number[]; lat: number[]; lon: number[]; speed: number[]; flagged: number[];
};
type Zone = { type: "Feature"; geometry: unknown; properties: { route_id: string; band: string; start: string; end: string; speed: number; zone_id: string } };
type Routes = { routes: { route_id: string; name?: string; polyline: [number, number][] }[] };
type Track = { t: Float64Array; lat: Float64Array; lon: Float64Array; speed: Float64Array; route: string };
type Flag = { t: number; lat: number; lon: number; bus: string; route: string };
type BusPoint = { position: [number, number]; speed: number; bus: string; route: string };

const BAND: Record<string, [number, number, number, number]> = {
  red: [179, 38, 30, 235], yellow: [255, 180, 0, 235], green: [31, 122, 77, 200],
};
const SPEEDS = [{ label: "5 min per second", v: 300 }, { label: "15 min per second", v: 900 }, { label: "30 min per second", v: 1800 }];
const START_AT = 10800; // open three simulated hours in, so slow stretches and flags are already on the map
const FLASH_SECONDS = 900;
const TRAIL_SECONDS = 1800;
type Info = { bus: string; route: string; speed: number } | null;

function upperBound(arr: Float64Array, x: number) {
  let lo = 0, hi = arr.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (arr[mid] <= x) lo = mid + 1; else hi = mid; }
  return lo;
}
function speedColor(s: number): [number, number, number, number] {
  if (s < 10) return [180, 35, 24, 245];
  if (s < 17) return [232, 150, 0, 245];
  return [29, 111, 165, 245];
}
function fmtTime(startMs: number, t: number) {
  const d = new Date(startMs + t * 1000);
  return d.toUTCString().replace(" GMT", " UTC").slice(0, 22);
}

export default function LiveMap() {
  const [replay, setReplay] = useState<Replay | null>(null);
  const [zones, setZones] = useState<Zone[]>([]);
  const [routes, setRoutes] = useState<Routes["routes"]>([]);
  const [lines, setLines] = useState<unknown>(null);
  const [error, setError] = useState<string | null>(null);

  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(900);
  const [route, setRoute] = useState("all");
  const [busSel, setBusSel] = useState("all");
  const [follow, setFollow] = useState(true);
  const [info, setInfo] = useState<Info>(null);
  const [showZones, setShowZones] = useState(true);
  const [showFlags, setShowFlags] = useState(true);
  const [clock, setClock] = useState(START_AT);

  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const overlay = useRef<MapboxOverlay | null>(null);
  const timeRef = useRef(START_AT);
  const live = useRef({ playing, speed, route, bus: busSel, follow, showZones, showFlags });
  const infoRef = useRef<Info>(null);
  useEffect(() => {
    live.current = { playing, speed, route, bus: busSel, follow, showZones, showFlags };
  }, [playing, speed, route, busSel, follow, showZones, showFlags]);

  useEffect(() => {
    const load = async () => {
      try {
        const [r, z, rt, ln] = await Promise.all([
          fetch("/data/replay.json").then((x) => x.json()),
          fetch("/data/zones.geojson").then((x) => x.json()),
          fetch("/data/routes.json").then((x) => x.json()),
          fetch("/data/cta_routes.geojson").then((x) => (x.ok ? x.json() : null)).catch(() => null),
        ]);
        setReplay(r); setZones(z.features); setRoutes(rt.routes); setLines(ln);
      } catch {
        setError("The data files could not be loaded.");
      }
    };
    load();
  }, []);

  const prepared = useMemo(() => {
    if (!replay) return null;
    const startMs = Date.parse(replay.start);
    const raw: { t: number[]; lat: number[]; lon: number[]; speed: number[] }[] = replay.buses.map(() => ({ t: [], lat: [], lon: [], speed: [] }));
    const busRoute: string[] = replay.buses.map(() => "");
    const flags: Flag[] = [];
    for (let i = 0; i < replay.t.length; i++) {
      const b = replay.bus[i];
      busRoute[b] = replay.routes[replay.route[i]];
      if (replay.flagged[i]) {
        flags.push({ t: replay.t[i], lat: replay.lat[i], lon: replay.lon[i], bus: replay.buses[b], route: busRoute[b] });
        continue; // flagged readings are not trusted for movement
      }
      raw[b].t.push(replay.t[i]); raw[b].lat.push(replay.lat[i]); raw[b].lon.push(replay.lon[i]); raw[b].speed.push(replay.speed[i]);
    }
    const tracks: Track[] = raw.map((r, i) => ({
      t: Float64Array.from(r.t), lat: Float64Array.from(r.lat), lon: Float64Array.from(r.lon), speed: Float64Array.from(r.speed), route: busRoute[i],
    }));
    const zs = zones
      .map((z) => ({ z, end: (Date.parse(z.properties.end) - startMs) / 1000 }))
      .sort((a, b) => a.end - b.end);
    return { startMs, tracks, flags, zones: zs, duration: replay.t[replay.t.length - 1] ?? 0 };
  }, [replay, zones]);

  // map setup
  useEffect(() => {
    if (!box.current || mapRef.current) return;
    maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
    const map = new maplibregl.Map({
      container: box.current,
      style: "https://tiles.openfreemap.org/styles/positron",
      center: [-87.63, 41.88], zoom: 10.6, attributionControl: { compact: true },
    });
    map.on("error", (e) => console.error("[map]", e.error?.message ?? e));
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    const ov = new MapboxOverlay({
      layers: [],
      getTooltip: ({ object }: { object?: unknown }) => {
        const o = object as Partial<BusPoint> | undefined;
        return o && o.bus ? { text: `${o.bus} (simulated) · route ${o.route} · ${Math.round(o.speed ?? 0)} mph` } : null;
      },
    });
    map.addControl(ov as unknown as maplibregl.IControl);
    mapRef.current = map; overlay.current = ov;
    return () => { map.remove(); mapRef.current = null; overlay.current = null; };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || routes.length === 0) return;
    if (busSel === "all") {
      const b = new maplibregl.LngLatBounds();
      for (const r of routes) if (route === "all" || r.route_id === route) for (const p of r.polyline) b.extend(p);
      map.fitBounds(b, { padding: 48, duration: 0, maxZoom: 13 });
    } else if (live.current.follow) {
      map.setZoom(13);
    }
  }, [routes, busSel, route]);

  const zoneCache = useRef<{ n: number; route: string; data: Zone[] }>({ n: -1, route: "", data: [] });

  const draw = useCallback((t: number) => {
    const ov = overlay.current;
    if (!ov || !prepared || !replay) return;
    const { route: routeSel, bus: sel, follow: fol, showZones: sz, showFlags: sf } = live.current;
    const selIdx = sel === "all" ? -1 : replay.buses.indexOf(sel);
    const rt = selIdx >= 0 ? prepared.tracks[selIdx].route : routeSel;
    const buses: BusPoint[] = [];
    let trail: [number, number][] = [];
    for (let i = 0; i < prepared.tracks.length; i++) {
      const tr = prepared.tracks[i];
      if (selIdx >= 0) { if (i !== selIdx) continue; } else if (rt !== "all" && tr.route !== rt) continue;
      const n = upperBound(tr.t, t);
      if (n === 0 || n >= tr.t.length) continue;
      const a = n - 1, b = n, span = tr.t[b] - tr.t[a];
      if (span > 900) continue;
      const f = span > 0 ? (t - tr.t[a]) / span : 0;
      const position: [number, number] = [tr.lon[a] + (tr.lon[b] - tr.lon[a]) * f, tr.lat[a] + (tr.lat[b] - tr.lat[a]) * f];
      buses.push({ position, speed: tr.speed[a] + (tr.speed[b] - tr.speed[a]) * f, bus: replay.buses[i], route: tr.route });
      if (i === selIdx) {
        for (let j = upperBound(tr.t, t - TRAIL_SECONDS); j < n; j++) trail.push([tr.lon[j], tr.lat[j]]);
        trail = [...trail, position];
      }
    }
    infoRef.current = selIdx >= 0 && buses.length ? { bus: buses[0].bus, route: buses[0].route, speed: buses[0].speed } : null;
    if (selIdx >= 0 && fol && buses.length) mapRef.current?.jumpTo({ center: buses[0].position });

    let zoneCount = 0;
    { let lo = 0, hi = prepared.zones.length; while (lo < hi) { const m = (lo + hi) >> 1; if (prepared.zones[m].end <= t) lo = m + 1; else hi = m; } zoneCount = lo; }
    if (zoneCache.current.n !== zoneCount || zoneCache.current.route !== rt) {
      const slice = prepared.zones.slice(0, zoneCount).map((x) => x.z).filter((z) => rt === "all" || z.properties.route_id === rt);
      zoneCache.current = { n: zoneCount, route: rt, data: slice };
    }

    const recent = sf
      ? prepared.flags.filter((f) => f.t <= t && t - f.t < FLASH_SECONDS && (selIdx >= 0 ? f.bus === sel : rt === "all" || f.route === rt))
      : [];

    ov.setProps({
      layers: [
        new GeoJsonLayer({
          id: "cta-lines", data: (lines ? { ...(lines as object), features: (lines as { features: { properties: { route: string } }[] }).features.filter((f) => rt === "all" || f.properties.route === rt) } : []) as never,
          stroked: true, filled: false, getLineColor: [23, 25, 28, selIdx >= 0 ? 150 : 110], getLineWidth: 2, lineWidthUnits: "pixels",
        }),
        new PathLayer({
          id: "routes", data: routes.filter((r) => rt === "all" || r.route_id === rt),
          getPath: (d: { polyline: [number, number][] }) => d.polyline, getColor: [23, 25, 28, selIdx >= 0 ? 200 : 150], getWidth: selIdx >= 0 ? 4 : 3, widthUnits: "pixels",
        }),
        new GeoJsonLayer({
          id: "zones", data: sz ? (zoneCache.current.data as never) : [], stroked: true, filled: false,
          getLineColor: (f: unknown) => BAND[(f as Zone).properties.band] ?? BAND.green, getLineWidth: 4, lineWidthUnits: "pixels", lineCapRounded: true,
        }),
        new PathLayer<{ path: [number, number][] }>({
          id: "trail", data: trail.length > 1 ? [{ path: trail }] : [], getPath: (d) => d.path,
          getColor: [29, 111, 165, 240], getWidth: 4, widthUnits: "pixels", capRounded: true, jointRounded: true,
        }),
        new ScatterplotLayer<Flag>({
          id: "flags", data: recent, getPosition: (d) => [d.lon, d.lat], stroked: true, filled: false,
          getLineColor: [180, 35, 24, 255], lineWidthMinPixels: 2, radiusUnits: "pixels",
          getRadius: (d) => 8 + 22 * ((t - d.t) / FLASH_SECONDS),
        }),
        new ScatterplotLayer<BusPoint>({
          id: "buses", data: buses, pickable: true, getPosition: (d) => d.position, radiusUnits: "pixels", getRadius: selIdx >= 0 ? 10 : 6,
          getFillColor: (d) => speedColor(d.speed), stroked: true, getLineColor: [255, 255, 255, 230], lineWidthMinPixels: 2,
        }),
      ],
    });
  }, [prepared, routes, replay, lines]);

  // animation loop
  useEffect(() => {
    if (!prepared) return;
    let raf = 0, last = performance.now(), lastUi = 0;
    const tick = (now: number) => {
      const dt = (now - last) / 1000; last = now;
      if (live.current.playing) {
        timeRef.current += dt * live.current.speed;
        if (timeRef.current > prepared.duration) timeRef.current = 0;
      }
      draw(timeRef.current);
      if (now - lastUi > 100) { lastUi = now; setClock(timeRef.current); setInfo(infoRef.current); }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [prepared, draw]);

  const stats = useMemo(() => {
    if (!prepared) return { zones: 0, flags: 0, busFlags: 0 };
    let zc = 0; for (const z of prepared.zones) { if (z.end <= clock) zc++; else break; }
    let fc = 0, bf = 0;
    for (const f of prepared.flags) if (f.t <= clock) { fc++; if (f.bus === busSel) bf++; }
    return { zones: zc, flags: fc, busFlags: bf };
  }, [prepared, clock, busSel]);

  const busOptions = useMemo(() => {
    if (!prepared || !replay) return [];
    return replay.buses.filter((_, i) => route === "all" || prepared.tracks[i].route === route);
  }, [prepared, replay, route]);

  if (error) return <p role="alert">{error}</p>;

  return (
    <section className={styles.wrap} aria-label="Fleet replay map">
      <div className={styles.mapbox}>
        <div ref={box} className={styles.map} />
        {!prepared && <div className={styles.loading}>Loading 40 hours of fleet data…</div>}
        <div className={styles.legend} aria-hidden="true">
          <span><i style={{ background: "rgb(29,111,165)" }} />17+ mph</span>
          <span><i style={{ background: "rgb(232,150,0)" }} />10–17 mph</span>
          <span><i style={{ background: "rgb(180,35,24)" }} />under 10 mph</span>
          <span><i className={styles.ring} />flagged event</span>
        </div>
        <div className={styles.badge} aria-hidden="true">Real CTA routes · simulated buses</div>
      </div>

      <div className={styles.controls}>
        <button type="button" id="play" onClick={() => setPlaying((p) => !p)} className={styles.play}>{playing ? "Pause" : "Play"}</button>
        <div className={styles.scrub}>
          <label htmlFor="time">Simulated time</label>
          <input id="time" type="range" min={0} max={Math.max(1, Math.floor(prepared?.duration ?? 1))} step={60} value={Math.floor(clock)}
            onChange={(e) => { timeRef.current = Number(e.target.value); setClock(timeRef.current); }} disabled={!prepared} />
          <output htmlFor="time">{prepared ? fmtTime(prepared.startMs, clock) : "–"}</output>
        </div>
        <div className={styles.field}>
          <label htmlFor="speed">Speed</label>
          <select id="speed" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {SPEEDS.map((s) => <option key={s.v} value={s.v}>{s.label}</option>)}
          </select>
        </div>
        <div className={styles.field}>
          <label htmlFor="route">Route</label>
          <select id="route" value={route} onChange={(e) => { setRoute(e.target.value); setBusSel("all"); }}>
            <option value="all">All routes</option>
            {routes.map((r) => <option key={r.route_id} value={r.route_id}>{r.route_id}{r.name ? ` · ${r.name}` : ""}</option>)}
          </select>
        </div>
        <div className={styles.field}>
          <label htmlFor="bus">Bus</label>
          <select id="bus" value={busSel} onChange={(e) => setBusSel(e.target.value)}>
            <option value="all">All buses</option>
            {busOptions.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
        </div>
        {busSel !== "all" && <label className={styles.check}><input id="follow-bus" type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />Follow bus</label>}
        <label className={styles.check}><input id="show-zones" type="checkbox" checked={showZones} onChange={(e) => setShowZones(e.target.checked)} />Slow stretches</label>
        <label className={styles.check}><input id="show-flags" type="checkbox" checked={showFlags} onChange={(e) => setShowFlags(e.target.checked)} />Flagged events</label>
      </div>

      {busSel !== "all" && (
        <p className={styles.busInfo} role="status">
          <b>{busSel}</b> on route <b>{info?.route ?? replay?.routes[0] ?? ""}</b>
          {info ? <> · {Math.round(info.speed)} mph now · </> : <> · no trusted reading at this moment · </>}
          {stats.busFlags.toLocaleString()} flagged readings so far. The blue line shows the last 30 simulated minutes.
        </p>
      )}

      <p className={styles.stats}>
        So far: <b>{stats.zones.toLocaleString()}</b> slow stretches found, <b>{stats.flags.toLocaleString()}</b> events flagged as anomalies.
        Buses are simulated on real CTA routes. Flagged readings are not used to move the buses.
      </p>
    </section>
  );
}
