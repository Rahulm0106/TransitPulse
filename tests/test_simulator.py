"""Simulator behavior: geometry, routes, fleet and injected faults."""

import copy
import json
import random
from datetime import datetime, timezone

import jsonschema
import pytest

from ingestion.glue_job import SCHEMA_PATH
from simulator.fleet import build_fleet
from simulator.geo import bearing_deg, destination_point, haversine_km
from simulator.injectors import ANOMALY_TYPES, CHICAGO_BOUNDS, DEFECT_TYPES, inject_anomaly, inject_defect
from simulator.routes import build_routes


def test_haversine_one_degree_of_latitude_is_about_111_km():
    assert haversine_km(41.0, -87.0, 42.0, -87.0) == pytest.approx(111.2, abs=0.3)


def test_haversine_is_symmetric_and_zero_for_same_point():
    assert haversine_km(41.88, -87.63, 41.9, -87.6) == pytest.approx(haversine_km(41.9, -87.6, 41.88, -87.63))
    assert haversine_km(41.88, -87.63, 41.88, -87.63) == 0


def test_destination_point_matches_requested_distance():
    lat, lon = destination_point(41.8781, -87.6298, 90, 6.0)
    assert haversine_km(41.8781, -87.6298, lat, lon) == pytest.approx(6.0, abs=0.05)


def test_bearing_points_east_and_north():
    assert bearing_deg(41.88, -87.63, 41.88, -87.5) == pytest.approx(90, abs=1)
    assert bearing_deg(41.88, -87.63, 41.95, -87.63) == pytest.approx(0, abs=1)


def test_routes_are_closed_loops_with_no_gap_at_the_wrap():
    routes = build_routes()
    assert sorted(routes) == [f"R{i:02d}" for i in range(1, 11)]
    for waypoints in routes.values():
        assert waypoints[0] == waypoints[-1]
        assert len(waypoints) > 10


def test_fleet_has_five_buses_per_route_and_is_repeatable_with_a_seed():
    buses, routes = build_fleet(seed=7)
    assert len(buses) == 50 and len(routes) == 10
    per_route = {}
    for b in buses:
        per_route[b.route.route_id] = per_route.get(b.route.route_id, 0) + 1
    assert set(per_route.values()) == {5}
    again, _ = build_fleet(seed=7)
    assert [b.base_speed_mph for b in buses] == [b.base_speed_mph for b in again]


def test_bus_step_produces_events_that_match_the_published_schema():
    with open(SCHEMA_PATH) as f:
        validator = jsonschema.Draft7Validator(json.load(f))
    buses, _ = build_fleet(seed=1)
    rng = random.Random(1)
    now = datetime(2026, 12, 2, tzinfo=timezone.utc)
    for bus in buses[:10]:
        event = bus.step(120, rng, now)
        assert list(validator.iter_errors(event)) == []
        assert 0 <= event["speed_mph"] <= 45


def _clean_event():
    return {"bus_id": "BUS001", "route_id": "R01", "latitude": 41.9, "longitude": -87.6, "speed_mph": 18.0,
            "heading": 90.0, "timestamp": "2026-12-02T10:00:00+00:00", "sensor_status": "ok", "odometer_km": 3.2}


def test_every_anomaly_type_is_injected_and_changes_the_right_field():
    seen = set()
    rng = random.Random(0)
    for _ in range(300):
        base = _clean_event()
        original = copy.deepcopy(base)
        out, kind = inject_anomaly(base, rng)
        assert base == original, "the input event must not be modified"
        seen.add(kind)
        if kind == "gps_jump":
            assert CHICAGO_BOUNDS["lat_min"] <= out["latitude"] <= CHICAGO_BOUNDS["lat_max"]
            assert (out["latitude"], out["longitude"]) != (original["latitude"], original["longitude"])
        elif kind == "impossible_speed":
            assert 90 <= out["speed_mph"] <= 250
        elif kind == "sensor_dropout":
            assert out["sensor_status"] == "failed"
        elif kind == "stale_timestamp":
            delta = datetime.fromisoformat(original["timestamp"]) - datetime.fromisoformat(out["timestamp"])
            assert 10 * 60 <= delta.total_seconds() <= 60 * 60
    assert seen == set(ANOMALY_TYPES)


def test_defect_types_all_occur_and_do_what_they_say():
    seen = set()
    rng = random.Random(3)
    last = "2026-12-02T10:00:00+00:00"
    for _ in range(400):
        base = _clean_event()
        out, kind = inject_defect(base, rng, last_timestamp_for_bus=last)
        seen.add(kind)
        if kind == "null_lat_lon":
            assert out["latitude"] is None or out["longitude"] is None
        elif kind == "duplicate_event":
            assert out == base
        elif kind == "out_of_order_timestamp":
            assert datetime.fromisoformat(out["timestamp"]) < datetime.fromisoformat(last)
        elif kind == "missing_field":
            assert len(out) == len(base) - 1
    assert seen == set(DEFECT_TYPES)
