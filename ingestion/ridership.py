"""Ingests CTA daily bus ridership by route from the City of Chicago open data
portal (dataset jyb9-n7fm), validates it, and loads it to the warehouse.

Flow: Socrata API (paged) -> validation with quarantine -> bronze Parquet
(partitioned by year) -> raw.raw_ridership_daily (idempotent upsert).

The raw dataset is downloaded at run time and is not stored in git. Data
provided by the Chicago Transit Authority; this project is not affiliated
with or endorsed by CTA.

Usage:
    python -m ingestion.ridership --bronze-dir bronze/ridership
"""

import argparse
import json
import os
import time
from datetime import date, datetime, timezone

import pandas as pd
import requests
from sqlalchemy import create_engine, text

from quality.connection import get_connection_string

API_URL = "https://data.cityofchicago.org/resource/jyb9-n7fm.json"
PAGE_SIZE = 50_000
VALID_DAYTYPES = {"W", "A", "U"}  # weekday, Saturday, Sunday/holiday
DDL = """
CREATE SCHEMA IF NOT EXISTS raw;
CREATE TABLE IF NOT EXISTS raw.raw_ridership_daily (
    route       TEXT        NOT NULL,
    ride_date   DATE        NOT NULL,
    daytype     TEXT        NOT NULL,
    rides       INTEGER     NOT NULL,
    loaded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (route, ride_date)
);
"""


def fetch_pages(page_size=PAGE_SIZE, session=None, max_rows=None):
    """Yields lists of raw records. Ordered by route and date so paging is stable."""
    http = session or requests.Session()
    offset = 0
    while True:
        for attempt in range(4):
            try:
                resp = http.get(API_URL, params={"$order": "route,date", "$limit": page_size, "$offset": offset}, timeout=90)
                resp.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        rows = resp.json()
        if not rows:
            return
        yield rows
        offset += len(rows)
        if len(rows) < page_size or (max_rows and offset >= max_rows):
            return


def validate(record):
    """Returns (clean_record, None) or (None, reason)."""
    route = record.get("route")
    if not route or not str(route).strip():
        return None, "missing_route"
    raw_date = record.get("date")
    try:
        d = datetime.fromisoformat(raw_date).date()
    except (TypeError, ValueError):
        return None, "invalid_date"
    if d > date.today():
        return None, "future_date"
    if record.get("daytype") not in VALID_DAYTYPES:
        return None, "invalid_daytype"
    try:
        rides = int(float(record.get("rides")))
    except (TypeError, ValueError):
        return None, "invalid_rides"
    if rides < 0:
        return None, "negative_rides"
    return {"route": str(route).strip(), "ride_date": d, "daytype": record["daytype"], "rides": rides}, None


def split_records(records):
    clean, quarantined = [], []
    for r in records:
        ok, reason = validate(r)
        if ok:
            clean.append(ok)
        else:
            quarantined.append({"reason_code": reason, "raw_record": json.dumps(r)})
    return clean, quarantined


def dedupe(clean):
    """Keeps the last record per (route, date). Returns (unique, duplicate_count)."""
    seen = {}
    for r in clean:
        seen[(r["route"], r["ride_date"])] = r
    return list(seen.values()), len(clean) - len(seen)


def write_bronze(clean, bronze_dir):
    df = pd.DataFrame(clean)
    df["year"] = pd.to_datetime(df["ride_date"]).dt.year
    files = []
    for year, grp in df.groupby("year"):
        part = os.path.join(bronze_dir, f"year={year}")
        os.makedirs(part, exist_ok=True)
        path = os.path.join(part, "part-0.parquet")
        grp.drop(columns=["year"]).to_parquet(path, index=False)
        files.append(path)
    return files


def load_to_warehouse(clean, engine):
    """Idempotent: re-running with the same data changes nothing."""
    df = pd.DataFrame(clean)
    with engine.begin() as conn:
        conn.execute(text(DDL))
        conn.execute(text("CREATE TEMP TABLE _stage (LIKE raw.raw_ridership_daily INCLUDING DEFAULTS) ON COMMIT DROP"))
        raw = conn.connection
        with raw.cursor() as cur:
            import io
            buf = io.StringIO()
            df[["route", "ride_date", "daytype", "rides"]].to_csv(buf, index=False, header=False)
            buf.seek(0)
            cur.copy_expert("COPY _stage (route, ride_date, daytype, rides) FROM STDIN WITH CSV", buf)
        conn.execute(text("""
            INSERT INTO raw.raw_ridership_daily (route, ride_date, daytype, rides)
            SELECT route, ride_date, daytype, rides FROM _stage
            ON CONFLICT (route, ride_date) DO UPDATE
              SET daytype = EXCLUDED.daytype, rides = EXCLUDED.rides, loaded_at = now()
        """))
        return conn.execute(text("SELECT count(*) FROM raw.raw_ridership_daily")).scalar()


def run(bronze_dir, quarantine_dir, max_rows=None, skip_load=False):
    records = []
    for page in fetch_pages(max_rows=max_rows):
        records.extend(page)
    clean, quarantined = split_records(records)
    clean, dupes = dedupe(clean)
    files = write_bronze(clean, bronze_dir) if clean else []

    if quarantined:
        os.makedirs(quarantine_dir, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        with open(os.path.join(quarantine_dir, f"ridership_{stamp}.jsonl"), "w") as f:
            for q in quarantined:
                f.write(json.dumps(q) + "\n")

    total = None
    if not skip_load and clean:
        total = load_to_warehouse(clean, create_engine(get_connection_string()))

    reasons = {}
    for q in quarantined:
        reasons[q["reason_code"]] = reasons.get(q["reason_code"], 0) + 1
    return {"rows_fetched": len(records), "rows_clean": len(clean), "rows_quarantined": len(quarantined),
            "duplicates_dropped": dupes, "quarantine_reasons": reasons, "bronze_files": len(files),
            "warehouse_rows": total}


def main():
    ap = argparse.ArgumentParser(description="Ingest CTA daily bus ridership")
    ap.add_argument("--bronze-dir", default="bronze/ridership")
    ap.add_argument("--quarantine-dir", default="quarantine")
    ap.add_argument("--max-rows", type=int, default=None, help="stop after about this many rows (for quick tests)")
    ap.add_argument("--skip-load", action="store_true")
    args = ap.parse_args()
    print(json.dumps(run(args.bronze_dir, args.quarantine_dir, args.max_rows, args.skip_load), indent=2))


if __name__ == "__main__":
    main()
