"""Local Pandas-based equivalent of an AWS Glue ETL job.

Reads new raw telemetry files, validates each record against
schema/vehicle_event_schema.json, quarantines anything that fails
structural validation (with a reason code), and writes everything else to
a bronze Parquet layer partitioned by date/route_id. See
docs/aws_glue_notes.md for how this maps onto a real Glue job.

Deliberate scope boundary: this job only catches structural defects
(missing/null/wrong-type fields, duplicate bus_id+timestamp within the
batch being processed). It does NOT catch physically-implausible-but-well-
typed anomalies (impossible speed, GPS jumps, stale timestamps, sensor
dropout) — those pass through to bronze on purpose, for the ML anomaly
detector (Phase 7) to flag. It also does not catch out-of-order timestamps
relative to previously-ingested history, since that requires state beyond
a single stateless batch — that's a Great Expectations check (Phase 5)
run against the full warehouse table.

Usage:
    python -m ingestion.glue_job --raw-dir raw --bronze-dir bronze \\
        --quarantine-dir quarantine --bookmark-path ingestion/state/bookmark.json
"""

import argparse
import csv
import glob
import json
import os
from datetime import datetime, timezone

import jsonschema
import pandas as pd

from ingestion.state import find_new_files, mark_processed

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema", "vehicle_event_schema.json")
NUMERIC_FIELDS = ["latitude", "longitude", "speed_mph", "heading", "odometer_km"]


def _load_schema():
    with open(SCHEMA_PATH) as f:
        return json.load(f)


def _read_raw_records(file_paths):
    """Yields (source_file, source_line, record_or_None, parse_error_or_None)."""
    for path in file_paths:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".json":
            with open(path) as f:
                for line_no, line in enumerate(f, start=1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError as e:
                        yield path, line_no, None, f"json_parse_error: {e}"
                        continue
                    yield path, line_no, record, None
        elif ext == ".csv":
            with open(path, newline="") as f:
                reader = csv.DictReader(f)
                for line_no, row in enumerate(reader, start=2):  # header consumes line 1
                    record = {k: (v if v != "" else None) for k, v in row.items()}
                    yield path, line_no, record, None


def _coerce_types(record):
    """CSV round-trips every value as a string; coerce numeric fields back
    before validation so CSV and JSON inputs are judged identically."""
    coerced = dict(record)
    for field in NUMERIC_FIELDS:
        val = coerced.get(field)
        if val is None or isinstance(val, (int, float)):
            continue
        try:
            coerced[field] = float(val)
        except (TypeError, ValueError):
            pass  # leave as-is; schema validation below will reject it
    return coerced


def _validate_record(record, validator):
    errors = list(validator.iter_errors(record))
    if errors:
        # Prefix each message with its field path (e.g. "latitude: None is
        # not of type 'number'") rather than jsonschema's bare message —
        # quality/quality_report.py greps this for lat/lon-specific
        # failures to compute a "% missing GPS events" metric, which a
        # generic "None is not of type 'number'" message can't distinguish
        # from any other null numeric field.
        formatted = []
        for e in errors:
            field = ".".join(str(p) for p in e.path) or "(root)"
            formatted.append(f"{field}: {e.message}")
        return False, "; ".join(formatted)

    ts = record.get("timestamp")
    try:
        datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return False, f"invalid_timestamp_format: {ts!r}"

    return True, None


def _count_reasons(quarantine_records):
    counts = {}
    for r in quarantine_records:
        counts[r["reason_code"]] = counts.get(r["reason_code"], 0) + 1
    return counts


def _write_bronze(records, bronze_dir, run_stamp):
    if not records:
        return []
    df = pd.DataFrame.from_records(records)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["date"] = df["timestamp"].dt.strftime("%Y-%m-%d")

    written = []
    for (date_val, route_id), group in df.groupby(["date", "route_id"]):
        part_dir = os.path.join(bronze_dir, f"date={date_val}", f"route_id={route_id}")
        os.makedirs(part_dir, exist_ok=True)
        out_path = os.path.join(part_dir, f"part-{run_stamp}.parquet")
        group.drop(columns=["date"]).to_parquet(out_path, index=False)
        written.append(out_path)
    return written


def _write_quarantine(records, quarantine_dir, run_stamp):
    if not records:
        return []
    os.makedirs(quarantine_dir, exist_ok=True)
    path = os.path.join(quarantine_dir, f"quarantine_{run_stamp}.jsonl")
    with open(path, "w") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    return [path]


def process_batch(input_files, bronze_dir, quarantine_dir, bookmark_path=None):
    """Validates and transforms a batch of raw files. Returns a summary dict
    with row counts, output file paths, and a quarantine reason breakdown."""
    input_files = sorted(input_files)
    schema = _load_schema()
    validator = jsonschema.Draft7Validator(schema)

    clean_records = []
    quarantine_records = []
    seen_keys = set()

    for path, line_no, record, parse_error in _read_raw_records(input_files):
        if parse_error:
            quarantine_records.append({
                "source_file": path,
                "source_line": line_no,
                "raw_record": None,
                "reason_code": "unparseable_record",
                "reason_detail": parse_error,
            })
            continue

        record = _coerce_types(record)
        is_valid, reason = _validate_record(record, validator)
        if not is_valid:
            quarantine_records.append({
                "source_file": path,
                "source_line": line_no,
                "raw_record": json.dumps(record),
                "reason_code": "schema_violation",
                "reason_detail": reason,
            })
            continue

        dedup_key = (record["bus_id"], record["timestamp"])
        if dedup_key in seen_keys:
            quarantine_records.append({
                "source_file": path,
                "source_line": line_no,
                "raw_record": json.dumps(record),
                "reason_code": "duplicate_bus_timestamp",
                "reason_detail": f"duplicate bus_id+timestamp already seen in this batch: {dedup_key}",
            })
            continue
        seen_keys.add(dedup_key)
        clean_records.append(record)

    rows_in = len(clean_records) + len(quarantine_records)
    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    bronze_files = _write_bronze(clean_records, bronze_dir, run_stamp)
    quarantine_files = _write_quarantine(quarantine_records, quarantine_dir, run_stamp)

    if bookmark_path:
        mark_processed(bookmark_path, input_files)

    return {
        "rows_in": rows_in,
        "rows_clean": len(clean_records),
        "rows_quarantined": len(quarantine_records),
        "quarantine_rate": (len(quarantine_records) / rows_in) if rows_in else 0.0,
        "input_files": input_files,
        "bronze_files": bronze_files,
        "quarantine_files": quarantine_files,
        "quarantine_reason_counts": _count_reasons(quarantine_records),
    }


def main():
    parser = argparse.ArgumentParser(description="TransitPulse Glue-style ingestion job (local Pandas equivalent)")
    parser.add_argument("--raw-dir", default="raw")
    parser.add_argument("--bronze-dir", default="bronze")
    parser.add_argument("--quarantine-dir", default="quarantine")
    parser.add_argument("--bookmark-path", default="ingestion/state/bookmark.json")
    parser.add_argument("--all", action="store_true", help="Ignore the bookmark and reprocess every raw file")
    args = parser.parse_args()

    if args.all:
        new_files = sorted(glob.glob(os.path.join(args.raw_dir, "**", "events_*.*"), recursive=True))
        bookmark_path = None
    else:
        new_files = find_new_files(args.raw_dir, args.bookmark_path)
        bookmark_path = args.bookmark_path

    if not new_files:
        print("No new raw files to process.")
        return

    summary = process_batch(new_files, args.bronze_dir, args.quarantine_dir, bookmark_path=bookmark_path)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
