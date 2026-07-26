"""Reconstructs route geometries from raw GPS traces, scores each
reconstructed segment for congestion relative to that route's own
free-flow speed, classifies into red/yellow/green delay bands, and
writes the result to geospatial.route_delay_zones (PostGIS) plus a
static PNG map as a sanity-check artifact.

Methodology (see docs/geospatial.md for the full writeup):

1. Pull every raw GPS point, grouped by (route_id, bus_id), sorted by
   time. A bus's own chronological trace is a real path *unless* two
   consecutive points are implausibly far apart — which happens for two
   reasons in this data: a `gps_jump` anomaly (lat/lon teleported, but
   nothing else about the event changed), or the bus completing a full
   loop and wrapping back near its route's start. Either way, that pair
   must NOT be drawn as a real path segment, so JUMP_THRESHOLD_KM splits
   the trace into a new run whenever it's exceeded.
2. Each run is chunked into zones of up to MAX_POINTS_PER_ZONE points, so
   the output table holds a manageable number of short multi-point
   LineStrings rather than either one route-length string (too coarse
   for a "per segment" score) or one row per point-pair (too many rows).
3. Each zone's speed is derived from actual GPS displacement / elapsed
   time — NOT the raw event's own reported speed_mph column. This is a
   deliberate, independent cross-check of the instrument reading, and it
   has a useful side effect: `impossible_speed` anomalies only overwrite
   the *reported* speed_mph field (see simulator/injectors.py), never
   lat/lon, so they're invisible to a GPS-derived speed calculation —
   this pipeline needs no special-case handling for them at all.
4. Each route's own free-flow baseline is the 90th percentile of its
   zones' GPS-derived speeds (a standard traffic-engineering proxy for
   free-flow speed) — deliberately NOT
   marts.fact_route_performance.route_free_flow_speed_mph, which is a
   MAX()-based anomaly guard-rail capped at 65mph for a different purpose
   (see that mart's SQL comment). Reusing it here would make nearly
   every real segment look severely delayed, since actual cruising speed
   is 12-30mph. fact_route_performance is still loaded, for a documented
   comparison against this script's own baseline, not as the delay_score
   denominator.

Usage:
    python -m geospatial.route_delay_analysis
"""

import math
import os
import uuid
from datetime import datetime, timezone

import geopandas as gpd
import matplotlib.pyplot as plt
import pandas as pd
from shapely.geometry import LineString
from sqlalchemy import create_engine, text

DDL_PATH = os.path.join(os.path.dirname(__file__), "sql", "route_delay_zones.sql")
MAP_OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "docs", "route_delay_map.png")

EARTH_RADIUS_KM = 6371.0088
JUMP_THRESHOLD_KM = 0.5
MAX_POINTS_PER_ZONE = 8
BASELINE_PERCENTILE = 0.90
DELAY_BAND_GREEN_MAX = 0.15
DELAY_BAND_YELLOW_MAX = 0.35


def get_engine():
    host = os.environ.get("WAREHOUSE_HOST", "localhost")
    port = os.environ.get("WAREHOUSE_PORT", "5434")
    db = os.environ.get("WAREHOUSE_DB", "transitpulse")
    user = os.environ.get("WAREHOUSE_USER", "transitpulse")
    password = os.environ.get("WAREHOUSE_PASSWORD", "transitpulse")
    return create_engine(f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}")


def ensure_schema(engine):
    with open(DDL_PATH) as f:
        ddl = f.read()
    with engine.begin() as conn:
        for statement in ddl.split(";"):
            statement = statement.strip()
            if statement:
                conn.execute(text(statement))


def haversine_km(lat1, lon1, lat2, lon2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def load_raw_points(engine):
    query = """
        SELECT bus_id, route_id, latitude, longitude, "timestamp"
        FROM raw.raw_vehicle_events
        ORDER BY route_id, bus_id, "timestamp"
    """
    return pd.read_sql(query, engine)


def load_route_baselines(engine):
    """fact_route_performance's own baseline — loaded for a documented
    comparison against this script's baseline, not used in delay_score."""
    query = "SELECT DISTINCT route_id, route_free_flow_speed_mph FROM marts.fact_route_performance"
    try:
        return pd.read_sql(query, engine)
    except Exception:
        return pd.DataFrame(columns=["route_id", "route_free_flow_speed_mph"])


def _zone_from_chunk(route_id, bus_id, chunk):
    coords = [(row["longitude"], row["latitude"]) for row in chunk]
    total_dist_km = sum(
        haversine_km(
            chunk[i - 1]["latitude"], chunk[i - 1]["longitude"],
            chunk[i]["latitude"], chunk[i]["longitude"],
        )
        for i in range(1, len(chunk))
    )
    start_ts = chunk[0]["timestamp"]
    end_ts = chunk[-1]["timestamp"]
    total_hours = (end_ts - start_ts).total_seconds() / 3600.0
    speed_mph = (total_dist_km / total_hours / 1.60934) if total_hours > 0 else 0.0

    return {
        "route_id": route_id,
        "bus_id": bus_id,
        "point_count": len(chunk),
        "segment_speed_mph": speed_mph,
        "start_timestamp": start_ts,
        "end_timestamp": end_ts,
        "geometry": LineString(coords),
    }


def build_segments(points_df):
    """Splits each bus's chronological points into spatially contiguous
    runs (breaking on jumps > JUMP_THRESHOLD_KM), then chunks each run
    into zones of up to MAX_POINTS_PER_ZONE points."""
    zones = []
    for (route_id, bus_id), group in points_df.groupby(["route_id", "bus_id"], sort=False):
        group = group.sort_values("timestamp").reset_index(drop=True)
        rows = [row for _, row in group.iterrows()]
        if not rows:
            continue

        def flush_run(run):
            for start in range(0, len(run), MAX_POINTS_PER_ZONE):
                chunk = run[start:start + MAX_POINTS_PER_ZONE]
                if len(chunk) >= 2:
                    zones.append(_zone_from_chunk(route_id, bus_id, chunk))

        current_run = [rows[0]]
        for i in range(1, len(rows)):
            dist_km = haversine_km(
                rows[i - 1]["latitude"], rows[i - 1]["longitude"],
                rows[i]["latitude"], rows[i]["longitude"],
            )
            if dist_km > JUMP_THRESHOLD_KM:
                flush_run(current_run)
                current_run = [rows[i]]
            else:
                current_run.append(rows[i])
        flush_run(current_run)

    return zones


def classify_delay(gdf):
    baselines = gdf.groupby("route_id")["segment_speed_mph"].quantile(BASELINE_PERCENTILE)
    gdf["route_baseline_speed_mph"] = gdf["route_id"].map(baselines)

    gdf["delay_score"] = (
        (gdf["route_baseline_speed_mph"] - gdf["segment_speed_mph"]).clip(lower=0)
        / gdf["route_baseline_speed_mph"]
    ).fillna(0)

    def band(score):
        if score < DELAY_BAND_GREEN_MAX:
            return "green"
        if score < DELAY_BAND_YELLOW_MAX:
            return "yellow"
        return "red"

    gdf["delay_band"] = gdf["delay_score"].apply(band)
    return gdf


def export_map(gdf, output_path):
    fig, ax = plt.subplots(figsize=(10, 10))
    colors = {"green": "#2ca02c", "yellow": "#d4a017", "red": "#d62728"}
    for band, color in colors.items():
        subset = gdf[gdf["delay_band"] == band]
        if not subset.empty:
            subset.plot(ax=ax, color=color, linewidth=2, label=f"{band} ({len(subset)})")
    ax.set_title("TransitPulse Route Delay Zones\n(reconstructed from raw GPS traces)")
    ax.set_xlabel("Longitude")
    ax.set_ylabel("Latitude")
    ax.legend(title="Delay band")
    ax.set_aspect("equal")
    fig.tight_layout()
    fig.savefig(output_path, dpi=150)
    plt.close(fig)


def write_to_postgis(engine, gdf):
    gdf = gdf.copy()
    gdf["zone_id"] = [str(uuid.uuid4()) for _ in range(len(gdf))]
    gdf["computed_at"] = datetime.now(timezone.utc)
    if gdf.crs is None:
        gdf = gdf.set_crs(epsg=4326)
    gdf = gdf.rename_geometry("geom")

    cols = [
        "zone_id", "route_id", "bus_id", "point_count", "segment_speed_mph",
        "route_baseline_speed_mph", "delay_score", "delay_band",
        "start_timestamp", "end_timestamp", "computed_at", "geom",
    ]
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE geospatial.route_delay_zones"))
    gdf[cols].to_postgis("route_delay_zones", engine, schema="geospatial", if_exists="append", index=False)


def main():
    engine = get_engine()
    ensure_schema(engine)

    points_df = load_raw_points(engine)
    if points_df.empty:
        print("No raw GPS points found in raw.raw_vehicle_events — run the pipeline first.")
        return

    baselines_df = load_route_baselines(engine)

    zones = build_segments(points_df)
    if not zones:
        print("No valid GPS segments reconstructed (every point was isolated or a jump).")
        return

    gdf = gpd.GeoDataFrame(zones, geometry="geometry", crs="EPSG:4326")
    gdf = classify_delay(gdf)

    write_to_postgis(engine, gdf)
    export_map(gdf, MAP_OUTPUT_PATH)

    band_counts = gdf["delay_band"].value_counts().to_dict()
    print(f"Wrote {len(gdf)} delay zones across {gdf['route_id'].nunique()} routes: {band_counts}")
    print(f"Map saved to {MAP_OUTPUT_PATH}")

    if not baselines_df.empty:
        own_baseline = gdf.groupby("route_id")["route_baseline_speed_mph"].first().reset_index()
        comparison = own_baseline.merge(baselines_df, on="route_id", how="left")
        comparison.columns = ["route_id", "geospatial_baseline_p90_mph", "mart_free_flow_capped_mph"]
        print("\nBaseline comparison (this script's 90th-percentile vs. fact_route_performance's MAX-capped):")
        print(comparison.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
