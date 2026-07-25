"""Loads bronze Parquet files into the Postgres warehouse
(raw.raw_vehicle_events) with an idempotent UPSERT keyed on
(bus_id, timestamp) — re-running the loader against the same bronze files
never creates duplicate rows, regardless of whether upstream bookmarking
already prevented the reprocessing.

See docs/warehouse_portability.md for exactly what changes to point this
at BigQuery or Snowflake instead of Postgres.

Usage:
    python -m ingestion.load_to_warehouse --bronze-dir bronze
"""

import argparse
import glob
import json
import os

import pandas as pd
from sqlalchemy import create_engine, text

DDL_PATH = os.path.join(os.path.dirname(__file__), "sql", "raw_vehicle_events.sql")

UPSERT_SQL = """
INSERT INTO raw.raw_vehicle_events (
    bus_id, route_id, latitude, longitude, speed_mph, heading,
    "timestamp", sensor_status, odometer_km, source_file
)
VALUES (
    :bus_id, :route_id, :latitude, :longitude, :speed_mph, :heading,
    :timestamp, :sensor_status, :odometer_km, :source_file
)
ON CONFLICT (bus_id, "timestamp") DO UPDATE SET
    route_id = EXCLUDED.route_id,
    latitude = EXCLUDED.latitude,
    longitude = EXCLUDED.longitude,
    speed_mph = EXCLUDED.speed_mph,
    heading = EXCLUDED.heading,
    sensor_status = EXCLUDED.sensor_status,
    odometer_km = EXCLUDED.odometer_km,
    source_file = EXCLUDED.source_file,
    loaded_at = now()
"""


def get_engine():
    host = os.environ.get("WAREHOUSE_HOST", "localhost")
    port = os.environ.get("WAREHOUSE_PORT", "5434")
    db = os.environ.get("WAREHOUSE_DB", "transitpulse")
    user = os.environ.get("WAREHOUSE_USER", "transitpulse")
    password = os.environ.get("WAREHOUSE_PASSWORD", "transitpulse")
    url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
    return create_engine(url)


def ensure_schema(engine):
    with open(DDL_PATH) as f:
        ddl = f.read()
    with engine.begin() as conn:
        for statement in ddl.split(";"):
            statement = statement.strip()
            if statement:
                conn.execute(text(statement))


def find_bronze_files(bronze_dir):
    return sorted(glob.glob(os.path.join(bronze_dir, "**", "*.parquet"), recursive=True))


def load_bronze_files(engine, bronze_files):
    total_rows = 0
    with engine.begin() as conn:
        for path in sorted(bronze_files):
            df = pd.read_parquet(path)
            df["source_file"] = path
            records = df.to_dict(orient="records")
            if records:
                conn.execute(text(UPSERT_SQL), records)
            total_rows += len(records)
    return total_rows


def load(bronze_dir=None, bronze_files=None):
    """Loads either an explicit list of bronze files, or every Parquet file
    found under bronze_dir if bronze_files is not given."""
    engine = get_engine()
    ensure_schema(engine)

    files = bronze_files if bronze_files is not None else find_bronze_files(bronze_dir)
    if not files:
        return {"files_loaded": 0, "rows_upserted": 0, "bronze_files": []}

    rows = load_bronze_files(engine, files)
    return {"files_loaded": len(files), "rows_upserted": rows, "bronze_files": sorted(files)}


def main():
    parser = argparse.ArgumentParser(description="Load bronze Parquet into the Postgres warehouse")
    parser.add_argument("--bronze-dir", default="bronze", help="Reload every Parquet file found under this directory")
    args = parser.parse_args()

    summary = load(bronze_dir=args.bronze_dir)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
