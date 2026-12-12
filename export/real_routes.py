"""Puts the simulated fleet on real CTA routes.

The simulator drives buses around ten generated loops. This step keeps every
simulated number (speeds, flags, delay zones) and changes only *where* they are
drawn: each simulated route is paired with one of ten major real CTA
routes (the nine busiest plus King Drive), and a bus that is a given fraction of the way around its simulated loop
is placed the same fraction of the way out and back along the real route line.

Real: route numbers, street names and route geometry (City of Chicago open
data, dataset 6uva-a5ei) and the ridership that ranks them.
Simulated: bus positions, speeds, sensor readings and anomalies.

    python -m export.real_routes --out web/public/data

Safe to run repeatedly: it does nothing once the snapshot already uses real routes.
"""

import argparse
import heapq
import json
import math
import os
import re

import numpy as np
import requests
import shapely
from shapely.geometry import LineString, MultiLineString, shape
from shapely.ops import linemerge, substring

from simulator.routes import build_routes

GEOMETRY_URL = "https://data.cityofchicago.org/resource/6uva-a5ei.geojson?$limit=500"
GEOMETRY_FILE = "cta_routes.geojson"
GEOMETRY_SOURCE = "City of Chicago Data Portal, CTA - Bus Routes (dataset 6uva-a5ei)"
N_ROUTES = 10
PINNED_ROUTES = ["3"]  # always include King Drive; it replaces the lowest-ranked pick
SIMPLIFY_DEG = 0.00008  # about 9 m
MIN_LOOP_M = 300  # ignore tiny turnaround loops
KX = math.cos(math.radians(41.88))  # shrinks longitude so distances are roughly metric


def select_routes(ridership, available, n=N_ROUTES, pinned=PINNED_ROUTES):
    """The n busiest operating routes (2019 weekday riders) that have geometry.

    Pinned routes are always included; they take the place of the lowest-ranked picks.
    """
    ranked = sorted(
        (r for r in ridership["routes"] if r["status"] == "operating" and r.get("weekday_2019") and r["route_id"] in available),
        key=lambda r: -r["weekday_2019"],
    )
    ids = [r["route_id"] for r in ranked]
    pins = [p for p in pinned if p in ids][:n]
    rest = [i for i in ids if i not in pins][: n - len(pins)]
    return sorted(pins + rest, key=ids.index)


def _pieces(geometry):
    geom = shape(geometry)
    merged = linemerge(geom) if isinstance(geom, MultiLineString) else geom
    return list(merged.geoms) if isinstance(merged, MultiLineString) else [merged]


def _raw_lines(geometry):
    geom = shape(geometry)
    return list(geom.geoms) if isinstance(geom, MultiLineString) else [geom]


def longest_path(geometry):
    """One continuous path along the whole route, end to end.

    CTA stores a route as many pieces (one per direction and stretch). Treat each piece as
    an edge between its two end points, find the two terminals that are furthest apart along
    the network, and chain the pieces between them. Loops at a terminal are ignored.
    """
    key = lambda c: (round(c[0], 5), round(c[1], 5))
    edges = {}  # (a, b) -> shortest piece joining them
    loops = {}  # node -> longest loop that starts and ends there (a downtown turnaround, say)
    for piece in _raw_lines(geometry):
        a, b = key(piece.coords[0]), key(piece.coords[-1])
        if a == b:
            if piece.length * 111320 > MIN_LOOP_M and piece.length > loops.get(a, piece).length - 1e-12:
                loops[a] = piece
            continue
        for u, v, line in ((a, b, piece), (b, a, LineString(list(piece.coords)[::-1]))):
            if (u, v) not in edges or line.length < edges[(u, v)].length:
                edges[(u, v)] = line
    if not edges:  # a route with no usable pieces: fall back to its longest one
        return max(_pieces(geometry), key=lambda g: g.length).simplify(SIMPLIFY_DEG, preserve_topology=False)
    adj = {}
    for (u, v), line in edges.items():
        adj.setdefault(u, []).append((v, line.length))

    def dijkstra(src):
        dist, prev, heap = {src: 0.0}, {}, [(0.0, src)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue
            for v, w in adj.get(u, []):
                if d + w < dist.get(v, float("inf")):
                    dist[v], prev[v] = d + w, u
                    heapq.heappush(heap, (d + w, v))
        return dist, prev

    start = next(iter(adj))
    far = max(*[dijkstra(start)[0].items()], key=lambda kv: kv[1])[0] if len(adj) > 1 else start
    dist, prev = dijkstra(far)
    end = max(dist, key=dist.get)
    path = [end]
    while path[-1] != far:
        path.append(prev[path[-1]])
    path.reverse()  # far -> end
    coords = []
    for u, v in zip(path, path[1:]):
        seg = list(edges[(u, v)].coords)
        coords.extend(seg if not coords else seg[1:])
    # A loop at either terminal is a turnaround: carry the route half-way round it.
    if far in loops:
        half = list(substring(loops[far], 0, loops[far].length / 2).coords)
        coords = half[::-1] + coords[1:]
    if end in loops:
        half = list(substring(loops[end], 0, loops[end].length / 2).coords)
        coords = coords + half[1:]
    return LineString(coords).simplify(SIMPLIFY_DEG, preserve_topology=False)


def full_geometry(geometry):
    """Every piece of the route (both directions, branches), simplified, for drawing."""
    geom = shape(geometry)
    merged = linemerge(geom) if isinstance(geom, MultiLineString) else geom
    parts = list(merged.geoms) if isinstance(merged, MultiLineString) else [merged]
    return [p.simplify(SIMPLIFY_DEG, preserve_topology=False) for p in parts if p.length * 111320 > 150]


def street_name(raw):
    """'79TH' -> '79th', 'CLARK' -> 'Clark', 'KIMBALL/HOMAN' -> 'Kimball/Homan'."""
    return re.sub(r"(?<=\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1).lower(), raw.title())


def fetch_geometry(path):
    resp = requests.get(GEOMETRY_URL, headers={"User-Agent": "transitpulse-export"}, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    by_route = {}
    for f in data["features"]:
        by_route[str(f["properties"]["route"])] = f
    return by_route


def scaled(line):
    return LineString([(x * KX, y) for x, y in line.coords])


def remap(sim_line, real_line, lons, lats):
    """Positions on the simulated loop -> positions on the real route (out and back)."""
    sim = scaled(sim_line)
    real = scaled(real_line)
    pts = shapely.points(np.asarray(lons) * KX, np.asarray(lats))
    p = shapely.line_locate_point(sim, pts) / sim.length  # 0..1 around the loop
    q = np.where(p < 0.5, 2 * p, 2 * (1 - p))  # 0..1 out, then back
    out = shapely.line_interpolate_point(real, q * real.length)
    return shapely.get_x(out) / KX, shapely.get_y(out)


def _load(out, name):
    with open(os.path.join(out, name)) as f:
        return json.load(f)


def _save(out, name, obj):
    path = os.path.join(out, name)
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f, separators=(",", ":"), allow_nan=False)
    os.replace(path + ".tmp", path)


def realize(out_dir):
    meta = _load(out_dir, "meta.json")
    if meta.get("route_map"):
        print("Snapshot already uses real CTA routes; nothing to do.")
        return meta["route_map"]

    ridership = _load(out_dir, "ridership.json")
    cache = os.path.join(out_dir, GEOMETRY_FILE)
    feats = {}
    if os.path.exists(cache):
        feats = {str(f["properties"]["route"]): f for f in _load(out_dir, GEOMETRY_FILE)["features"]}
    chosen = select_routes(ridership, set(feats))
    if len(chosen) < N_ROUTES:  # no cache, or it does not cover today's top routes: ask the portal
        feats = fetch_geometry(cache)
        chosen = select_routes(ridership, set(feats))
    if len(chosen) < N_ROUTES:
        raise SystemExit(f"Only {len(chosen)} real routes found with geometry; need {N_ROUTES}")

    sim_loops = {rid: LineString([(lon, lat) for lat, lon in pts]) for rid, pts in build_routes().items()}
    sim_ids = sorted(sim_loops)
    real_lines = {rid: longest_path(feats[rid]["geometry"]) for rid in chosen}
    drawn = {rid: full_geometry(feats[rid]["geometry"]) for rid in chosen}
    route_map = {sim: {"route": real, "name": street_name(feats[real]["properties"]["name"])}
                 for sim, real in zip(sim_ids, chosen)}

    # Real route lines, kept for the map.
    _save(out_dir, GEOMETRY_FILE, {
        "type": "FeatureCollection", "source": GEOMETRY_SOURCE,
        "features": [{"type": "Feature", "properties": {"route": rid, "name": route_map[s]["name"]},
                      "geometry": {"type": "MultiLineString",
                                   "coordinates": [[[round(x, 5), round(y, 5)] for x, y in part.coords] for part in drawn[rid]]}}
                     for s, rid in ((s, m["route"]) for s, m in route_map.items())],
    })

    ren = {s: m["route"] for s, m in route_map.items()}

    # replay: rename routes and move every position
    rp = _load(out_dir, "replay.json")
    route_idx = np.asarray(rp["route"])
    lat, lon = np.asarray(rp["lat"], float), np.asarray(rp["lon"], float)
    for i, sim_id in enumerate(rp["routes"]):
        mask = route_idx == i
        if mask.any():
            lo, la = remap(sim_loops[sim_id], real_lines[ren[sim_id]], lon[mask], lat[mask])
            lon[mask], lat[mask] = lo, la
    rp["lat"], rp["lon"] = [round(float(v), 5) for v in lat], [round(float(v), 5) for v in lon]
    rp["routes"] = [ren[r] for r in rp["routes"]]
    _save(out_dir, "replay.json", rp)

    # delay zones: remap each coordinate along its own route
    zones = _load(out_dir, "zones.geojson")
    for f in zones["features"]:
        sim_id = f["properties"]["route_id"]
        coords = f["geometry"]["coordinates"]
        lo, la = remap(sim_loops[sim_id], real_lines[ren[sim_id]], [c[0] for c in coords], [c[1] for c in coords])
        f["geometry"]["coordinates"] = [[round(float(x), 5), round(float(y), 5)] for x, y in zip(lo, la)]
        f["properties"]["route_id"] = ren[sim_id]
    _save(out_dir, "zones.geojson", zones)

    routes = _load(out_dir, "routes.json")
    for r in routes["routes"]:
        sim_id = r["route_id"]
        r["route_id"] = ren[sim_id]
        r["name"] = route_map[sim_id]["name"]
        r["polyline"] = [[round(x, 5), round(y, 5)] for x, y in real_lines[ren[sim_id]].coords]
    _save(out_dir, "routes.json", routes)

    for name, key in (("vehicles.json", "vehicles"), ("anomalies.json", "flagged")):
        d = _load(out_dir, name)
        for row in d[key]:
            row["route_id"] = ren.get(row["route_id"], row["route_id"])
        _save(out_dir, name, d)

    meta["route_map"] = route_map
    meta["data_note"] = (
        "Routes, route numbers, street names and ridership are real CTA data. Bus positions, speeds, "
        "sensor readings and anomalies are simulated: no real vehicles or people."
    )
    meta["geometry_source"] = GEOMETRY_SOURCE
    _save(out_dir, "meta.json", meta)
    print("Mapped simulated routes to real CTA routes:", ", ".join(f"{s}->{m['route']}" for s, m in route_map.items()))
    return route_map


def main():
    ap = argparse.ArgumentParser(description="Place the simulated fleet on real CTA routes")
    ap.add_argument("--out", default="web/public/data")
    realize(ap.parse_args().out)


if __name__ == "__main__":
    main()
