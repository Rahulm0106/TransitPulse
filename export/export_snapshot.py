"""Exports the warehouse marts, anomaly flags, delay zones and quality results
to small static JSON files so a web app can show them without a database.

Run after the pipeline (dbt build, quality checkpoint, ML scripts, geospatial):

    python -m export.export_snapshot --out web/public/data

Every file is written atomically and the total size is checked against a
budget, so a broken run never leaves a half-written snapshot behind.
"""

import argparse
import glob
import json
import os
from collections import Counter
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import create_engine, text

from quality.connection import get_connection_string
from export.real_routes import realize
from simulator.routes import build_routes

SIZE_BUDGET_MB = 10
MIN_HOUR_EVENTS = 20


def write_json(out_dir, name, obj):
    path = os.path.join(out_dir, name)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(obj, f, separators=(",", ":"), default=str, allow_nan=False)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return os.path.getsize(path)


def clean(df):
    """Replace NaN/NaT with None so the JSON stays valid."""
    return df.astype(object).where(pd.notnull(df), None)


def records(df):
    return clean(df).to_dict(orient="records")


def export_routes(conn):
    polylines = {rid: [[round(lon, 5), round(lat, 5)] for lat, lon in pts] for rid, pts in build_routes().items()}
    perf = pd.read_sql(text("select * from marts.fact_route_performance order by route_id, event_date"), conn)
    hourly = pd.read_sql(text("""
        select r.route_id,
               to_char(date_trunc('hour', r.timestamp at time zone 'UTC'), 'YYYY-MM-DD"T"HH24:MI:SS"Z"') as hour,
               count(*) as events,
               round(avg(r.speed_mph)::numeric, 2) as avg_speed_all,
               round((avg(r.speed_mph) filter (where not coalesce(f.is_flagged, false)))::numeric, 2) as avg_speed_clean,
               count(*) filter (where f.is_flagged) as flagged
        from raw.raw_vehicle_events r
        left join ml.anomaly_flags f on f.bus_id = r.bus_id and f.timestamp = r.timestamp
        group by 1, 2 order by 1, 2
    """), conn)
    # Slowdown is measured against each route's own typical speed: the 75th percentile of its hourly
    # average speed after removing flagged events (hours with fewer than MIN_HOUR_EVENTS events are ignored).
    hourly["avg_speed_clean"] = hourly["avg_speed_clean"].astype(float)
    hourly["avg_speed_all"] = hourly["avg_speed_all"].astype(float)
    out = []
    for rid in sorted(polylines):
        h = hourly[hourly.route_id == rid].drop(columns=["route_id"]).copy()
        solid = h[h.events >= MIN_HOUR_EVENTS]
        typical = float(solid.avg_speed_clean.quantile(0.75))
        h["slowdown_pct"] = (1 - h.avg_speed_clean / typical).clip(lower=0).round(4)
        weight = solid.events
        avg_slow = float(((1 - solid.avg_speed_clean / typical).clip(lower=0) * weight).sum() / weight.sum())
        out.append({"route_id": rid, "polyline": polylines[rid], "typical_speed_mph": round(typical, 2),
                    "avg_slowdown_pct": round(avg_slow, 4),
                    "daily": records(perf[perf.route_id == rid].drop(columns=["route_id"])),
                    "hourly": records(h)})
    return {"routes": out, "method": "slowdown = 1 - hourly clean average speed / route typical speed (75th percentile of its hourly clean averages)"}


def export_ridership(conn):
    """Real CTA ridership: yearly totals, monthly citywide by day type, per-route recovery."""
    annual = pd.read_sql(text("select year, total_rides, months_of_data, avg_rides_per_month, routes_reporting from marts.fact_ridership_annual order by year"), conn)
    for c in ("total_rides", "avg_rides_per_month"):
        annual[c] = annual[c].astype(float)
    # Citywide average rides per service day, by month and day type, counting only routes that
    # ran in both 2019 and the latest 12 months, so the comparison is like for like.
    monthly = pd.read_sql(text("""
        with ops as (select route_id from marts.fact_route_recovery where status = 'operating'),
        daily as (
            select s.ride_date, s.day_type, sum(s.rides) as rides
            from staging.stg_ridership_daily s join ops using (route_id)
            where s.ride_date >= '2015-01-01'
            group by 1, 2
        )
        select to_char(date_trunc('month', ride_date), 'YYYY-MM') as month, day_type,
               round(avg(rides))::bigint as avg_rides_per_day
        from daily group by 1, 2 order by 1, 2
    """), conn)
    table = {}
    for r in monthly.itertuples():
        table.setdefault(r.month, {})[r.day_type] = int(r.avg_rides_per_day)
    months = [{"month": m, **v} for m, v in sorted(table.items())]
    rec = pd.read_sql(text("select * from marts.fact_route_recovery order by weekday_2019 desc nulls last, route_id"), conn)
    for c in ("weekday_2019", "weekday_2020", "weekday_latest_12m", "recovery_ratio"):
        rec[c] = rec[c].astype(float)
    for c in ("first_service_day", "last_service_day", "data_through"):
        rec[c] = rec[c].map(lambda d: d.isoformat() if pd.notnull(d) else None)
    status_counts = rec.status.value_counts().to_dict()
    op = rec[rec.status == "operating"].recovery_ratio.dropna()
    daytype = pd.read_sql(text("""
        with ops as (select route_id from marts.fact_route_recovery where status = 'operating'),
        daily as (select s.ride_date, s.day_type, sum(s.rides) as rides from staging.stg_ridership_daily s join ops using (route_id) group by 1, 2),
        bounds as (select max(ride_date) as last_day from daily)
        select day_type,
               avg(rides) filter (where extract(year from ride_date) = 2019) as y2019,
               avg(rides) filter (where ride_date > last_day - interval '1 year') as latest
        from daily cross join bounds group by 1 order by 1
    """), conn)
    daytype["ratio"] = (daytype.latest / daytype.y2019).round(4)
    through = conn.execute(text("select max(ride_date), count(*) from raw.raw_ridership_daily")).one()
    return {
        "annual": records(annual), "monthly": months, "routes": records(rec), "status_counts": status_counts,
        "median_recovery": round(float(op.median()), 4), "operating_routes": int(len(op)),
        "share_above_2019": round(float((op >= 1).mean()), 4),
        "day_type": records(daytype.astype({"y2019": float, "latest": float, "ratio": float})),
        "data_through": through[0].isoformat(), "rows": int(through[1]),
        "source": "Chicago Transit Authority, via City of Chicago Data Portal (dataset jyb9-n7fm). Not affiliated with or endorsed by CTA.",
    }


def export_zones(conn):
    rows = conn.execute(text("""
        select zone_id, route_id, bus_id, delay_band, delay_score, segment_speed_mph,
               route_baseline_speed_mph, start_timestamp, end_timestamp, ST_AsGeoJSON(geom, 5) as g
        from geospatial.route_delay_zones order by zone_id
    """)).fetchall()
    feats = []
    for r in rows:
        feats.append({"type": "Feature", "geometry": json.loads(r.g), "properties": {
            "zone_id": r.zone_id, "route_id": r.route_id, "bus_id": r.bus_id, "band": r.delay_band,
            "score": round(r.delay_score, 3), "speed": round(r.segment_speed_mph, 1),
            "baseline": round(r.route_baseline_speed_mph, 1),
            "start": r.start_timestamp.isoformat(), "end": r.end_timestamp.isoformat()}})
    return {"type": "FeatureCollection", "features": feats}


def export_replay(conn):
    """Columnar bus positions for the map animation: small and fast to parse."""
    df = pd.read_sql(text("""
        select r.bus_id, r.route_id, r.latitude, r.longitude, r.speed_mph, r.timestamp,
               coalesce(f.is_flagged, false) as flagged
        from raw.raw_vehicle_events r
        left join ml.anomaly_flags f on f.bus_id = r.bus_id and f.timestamp = r.timestamp
        order by r.timestamp
    """), conn)
    t0 = df.timestamp.min()
    buses = sorted(df.bus_id.unique())
    bus_idx = {b: i for i, b in enumerate(buses)}
    routes = sorted(df.route_id.unique())
    route_idx = {r: i for i, r in enumerate(routes)}
    return {
        "start": t0.isoformat(),
        "buses": buses, "routes": routes,
        "t": ((df.timestamp - t0).dt.total_seconds()).round().astype(int).tolist(),
        "bus": df.bus_id.map(bus_idx).tolist(),
        "route": df.route_id.map(route_idx).tolist(),
        "lat": df.latitude.round(5).tolist(),
        "lon": df.longitude.round(5).tolist(),
        "speed": df.speed_mph.round(1).tolist(),
        "flagged": df.flagged.astype(int).tolist(),
    }


def export_anomalies(conn, results_dir):
    flagged = pd.read_sql(text("""
        select bus_id, route_id, timestamp, speed_mph, implied_speed_mph, gps_delta_km,
               seconds_since_prev_event, sensor_status_failed, anomaly_score, is_true_anomaly, true_anomaly_type
        from ml.anomaly_flags where is_flagged order by anomaly_score desc
    """), conn)
    flagged["timestamp"] = flagged["timestamp"].map(lambda t: t.isoformat())
    scores = pd.read_sql(text("select anomaly_score, is_flagged, is_true_anomaly from ml.anomaly_flags"), conn)
    bins = pd.cut(scores.anomaly_score, bins=30)
    hist = scores.groupby([bins, "is_true_anomaly"], observed=False).size().unstack(fill_value=0)
    histogram = [{"lo": round(i.left, 4), "hi": round(i.right, 4), "normal": int(row.get(False, 0)), "anomaly": int(row.get(True, 0))}
                 for i, row in hist.iterrows()]
    with open(os.path.join(results_dir, "anomaly_detection_evaluation.json")) as f:
        evaluation = json.load(f)
    with open(os.path.join(results_dir, "delay_prediction_evaluation.json")) as f:
        delay_model = json.load(f)
    return {"evaluation": evaluation, "delay_model": delay_model, "histogram": histogram, "flagged": records(flagged)}


def export_vehicles(conn):
    df = pd.read_sql(text("select * from marts.fact_vehicle_health order by sensor_failure_rate desc, bus_id"), conn)
    for c in ("total_event_count", "total_failed_count", "total_estimated_downtime_minutes"):
        df[c] = df[c].astype(float)
    df["last_seen_at"] = df["last_seen_at"].map(lambda t: t.isoformat() if pd.notnull(t) else None)
    return {"vehicles": records(df)}


def export_quality(conn, dbt_results_path, quarantine_dir):
    snaps = pd.read_sql(text("select * from quality.pipeline_health_snapshots order by run_at"), conn)
    for c in ("run_at", "ge_last_run_at", "last_successful_dag_run_at"):
        snaps[c] = snaps[c].map(lambda t: t.isoformat() if pd.notnull(t) else None)
    reasons = Counter()
    for p in glob.glob(os.path.join(quarantine_dir, "*.jsonl")):
        with open(p) as f:
            for line in f:
                reasons[json.loads(line).get("reason_code", "unknown")] += 1
    dbt = {"statuses": {}, "tests": []}
    if os.path.exists(dbt_results_path):
        with open(dbt_results_path) as f:
            res = json.load(f)
        dbt["generated_at"] = res["metadata"]["generated_at"]
        dbt["statuses"] = dict(Counter(r["status"] for r in res["results"]))
        dbt["tests"] = [{"id": r["unique_id"].split(".")[2],
                         "kind": r["unique_id"].split(".")[0], "status": r["status"]} for r in res["results"]]
    return {"snapshots": records(snaps), "quarantine_reasons": dict(reasons), "dbt": dbt}


def main():
    ap = argparse.ArgumentParser(description="Export a static snapshot for the TransitPulse web app")
    ap.add_argument("--out", default="web/public/data")
    ap.add_argument("--results-dir", default="ml/results")
    ap.add_argument("--dbt-results", default="dbt_project/target/run_results.json")
    ap.add_argument("--quarantine-dir", default="quarantine")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    engine = create_engine(get_connection_string())
    sizes = {}
    with engine.connect() as conn:
        raw = conn.execute(text("select count(*), min(timestamp), max(timestamp), count(distinct bus_id) from raw.raw_vehicle_events")).one()
        zones = export_zones(conn)
        anomalies = export_anomalies(conn, args.results_dir)
        sizes["routes.json"] = write_json(args.out, "routes.json", export_routes(conn))
        sizes["zones.geojson"] = write_json(args.out, "zones.geojson", zones)
        sizes["replay.json"] = write_json(args.out, "replay.json", export_replay(conn))
        sizes["anomalies.json"] = write_json(args.out, "anomalies.json", anomalies)
        sizes["vehicles.json"] = write_json(args.out, "vehicles.json", export_vehicles(conn))
        quality = export_quality(conn, args.dbt_results, args.quarantine_dir)
        sizes["quality.json"] = write_json(args.out, "quality.json", quality)
        if conn.execute(text("select to_regclass('marts.fact_route_recovery')")).scalar():
            sizes["ridership.json"] = write_json(args.out, "ridership.json", export_ridership(conn))

    m = anomalies["evaluation"]["metrics"]
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_note": "Synthetic fleet telemetry from the TransitPulse simulator. No real vehicles or people.",
        "events": int(raw[0]), "first_event": raw[1].isoformat(), "last_event": raw[2].isoformat(), "buses": int(raw[3]),
        "flagged": len(anomalies["flagged"]), "delay_zones": len(zones["features"]),
        "model": {"precision": m["precision"], "recall": m["recall"], "f1": m["f1"],
                  "contamination": anomalies["evaluation"]["chosen_contamination"]},
    }
    sizes["meta.json"] = write_json(args.out, "meta.json", meta)

    # Draw the simulated fleet on real CTA routes (needs ridership.json to rank them).
    if "ridership.json" in sizes:
        realize(args.out)
        sizes["cta_routes.geojson"] = os.path.getsize(os.path.join(args.out, "cta_routes.geojson"))

    total = sum(sizes.values()) / 1e6
    for name, size in sorted(sizes.items()):
        print(f"{name:18s} {size/1e3:9.1f} KB")
    print(f"total {total:.2f} MB")
    if total > SIZE_BUDGET_MB:
        raise SystemExit(f"Snapshot is {total:.1f} MB, over the {SIZE_BUDGET_MB} MB budget")


if __name__ == "__main__":
    main()
