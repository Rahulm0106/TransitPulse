"""Injects two independent, orthogonal classes of bad data into an otherwise
clean event:

- Anomalies: physically implausible readings a downstream ML model should
  learn to flag (the vehicle is fine, the *reading* is wrong/suspicious).
- Defects: data-quality problems a schema/expectation check should catch
  (the pipeline mishandled the record, independent of vehicle behavior).

Each event independently rolls for an anomaly and a defect, so a small
fraction of events may carry both.
"""

import copy
from datetime import datetime, timedelta

ANOMALY_TYPES = ["gps_jump", "impossible_speed", "sensor_dropout", "stale_timestamp"]
DEFECT_TYPES = ["null_lat_lon", "duplicate_event", "out_of_order_timestamp", "missing_field"]

# Wider than the routes' actual footprint, so a jump is unambiguously a jump.
CHICAGO_BOUNDS = {"lat_min": 41.60, "lat_max": 42.05, "lon_min": -87.95, "lon_max": -87.50}

MISSING_FIELD_CANDIDATES = ["speed_mph", "heading", "sensor_status", "odometer_km"]


def inject_anomaly(event, rng):
    anomaly_type = rng.choice(ANOMALY_TYPES)
    event = copy.deepcopy(event)

    if anomaly_type == "gps_jump":
        event["latitude"] = round(rng.uniform(CHICAGO_BOUNDS["lat_min"], CHICAGO_BOUNDS["lat_max"]), 6)
        event["longitude"] = round(rng.uniform(CHICAGO_BOUNDS["lon_min"], CHICAGO_BOUNDS["lon_max"]), 6)
    elif anomaly_type == "impossible_speed":
        event["speed_mph"] = round(rng.uniform(90, 250), 1)
    elif anomaly_type == "sensor_dropout":
        event["sensor_status"] = "failed"
    elif anomaly_type == "stale_timestamp":
        ts = datetime.fromisoformat(event["timestamp"])
        ts -= timedelta(minutes=rng.uniform(10, 60))
        event["timestamp"] = ts.isoformat()

    return event, anomaly_type


def inject_defect(event, rng, last_timestamp_for_bus=None):
    defect_type = rng.choice(DEFECT_TYPES)
    event = copy.deepcopy(event)

    if defect_type == "null_lat_lon":
        key = "latitude" if rng.random() < 0.5 else "longitude"
        event[key] = None
    elif defect_type == "duplicate_event":
        pass  # caller re-emits this exact event a second time with the same bus_id+timestamp
    elif defect_type == "out_of_order_timestamp":
        anchor = datetime.fromisoformat(last_timestamp_for_bus or event["timestamp"])
        anchor -= timedelta(seconds=rng.uniform(5, 90))
        event["timestamp"] = anchor.isoformat()
    elif defect_type == "missing_field":
        field_name = rng.choice(MISSING_FIELD_CANDIDATES)
        event.pop(field_name, None)

    return event, defect_type
