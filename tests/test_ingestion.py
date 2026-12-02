"""Ingestion validation: good rows reach bronze, bad rows are quarantined with a reason."""

import json

import pandas as pd

from ingestion.glue_job import process_batch
from ingestion.state import find_new_files, load_bookmark


def event(**over):
    base = {"bus_id": "BUS001", "route_id": "R01", "latitude": 41.9, "longitude": -87.6, "speed_mph": 18.0,
            "heading": 90.0, "timestamp": "2026-12-02T10:00:00+00:00", "sensor_status": "ok", "odometer_km": 3.2}
    base.update(over)
    return base


def write_raw(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(l if isinstance(l, str) else json.dumps(l) for l in lines) + "\n")
    return str(path)


def run(tmp_path, lines):
    raw = write_raw(tmp_path / "raw" / "events_1.json", lines)
    summary = process_batch([raw], str(tmp_path / "bronze"), str(tmp_path / "quarantine"),
                            bookmark_path=str(tmp_path / "state" / "bookmark.json"))
    return raw, summary


def test_clean_rows_are_written_to_partitioned_parquet(tmp_path):
    _, s = run(tmp_path, [event(), event(bus_id="BUS002", route_id="R02", timestamp="2026-12-02T10:00:05+00:00")])
    assert (s["rows_in"], s["rows_clean"], s["rows_quarantined"]) == (2, 2, 0)
    files = sorted((tmp_path / "bronze").rglob("*.parquet"))
    assert {f.parent.name for f in files} == {"route_id=R01", "route_id=R02"}
    assert sum(len(pd.read_parquet(f)) for f in files) == 2


def test_null_coordinates_are_quarantined_as_schema_violations(tmp_path):
    _, s = run(tmp_path, [event(), event(bus_id="BUS002", latitude=None)])
    assert s["rows_clean"] == 1 and s["rows_quarantined"] == 1
    assert s["quarantine_reason_counts"] == {"schema_violation": 1}
    rec = json.loads(next((tmp_path / "quarantine").glob("*.jsonl")).read_text().splitlines()[0])
    assert "latitude" in rec["reason_detail"]


def test_missing_field_and_bad_status_are_rejected(tmp_path):
    bad = event(bus_id="BUS003")
    del bad["speed_mph"]
    _, s = run(tmp_path, [bad, event(bus_id="BUS004", sensor_status="exploded")])
    assert s["rows_clean"] == 0 and s["quarantine_reason_counts"] == {"schema_violation": 2}


def test_duplicate_bus_and_timestamp_keeps_the_first_only(tmp_path):
    _, s = run(tmp_path, [event(), event()])
    assert s["rows_clean"] == 1
    assert s["quarantine_reason_counts"] == {"duplicate_bus_timestamp": 1}


def test_unparseable_line_is_quarantined_not_fatal(tmp_path):
    _, s = run(tmp_path, [event(), "{not json"])
    assert s["rows_clean"] == 1
    assert s["quarantine_reason_counts"] == {"unparseable_record": 1}


def test_quarantine_rate_is_the_share_of_rejected_rows(tmp_path):
    _, s = run(tmp_path, [event(), event(bus_id="BUS002", latitude=None), event(bus_id="BUS003", longitude=None), event(bus_id="BUS004", timestamp="2026-12-02T10:01:00+00:00")])
    assert s["quarantine_rate"] == 0.5


def test_bookmark_prevents_reprocessing_the_same_file(tmp_path):
    raw, _ = run(tmp_path, [event()])
    bookmark = str(tmp_path / "state" / "bookmark.json")
    assert raw in load_bookmark(bookmark)
    assert find_new_files(str(tmp_path / "raw"), bookmark) == []
