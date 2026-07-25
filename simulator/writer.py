"""Output writers: a Hive-style date/hour-partitioned batch writer that
mimics what would land in an S3 raw zone, and a ground-truth logger that
records exactly which events were tampered with — so anomaly/defect
detection built in later phases can be scored against a known answer key
instead of "it runs."
"""

import csv
import json
import os
from datetime import datetime, timezone

EVENT_FIELDS = [
    "bus_id", "route_id", "latitude", "longitude", "speed_mph",
    "heading", "timestamp", "sensor_status", "odometer_km",
]


class PartitionedWriter:
    def __init__(self, output_dir, fmt="json"):
        self.output_dir = output_dir
        self.fmt = fmt
        self._buffer = []
        self._batch_seq = 0

    def add(self, event):
        ts = event.get("timestamp")
        try:
            dt = datetime.fromisoformat(ts) if ts else datetime.now(timezone.utc)
        except (TypeError, ValueError):
            dt = datetime.now(timezone.utc)
        partition = (dt.strftime("%Y-%m-%d"), dt.strftime("%H"))
        self._buffer.append((partition, event))

    def __len__(self):
        return len(self._buffer)

    def flush(self):
        if not self._buffer:
            return []

        by_partition = {}
        for partition, event in self._buffer:
            by_partition.setdefault(partition, []).append(event)
        self._buffer.clear()

        written_files = []
        for (date_str, hour_str), events in by_partition.items():
            part_dir = os.path.join(self.output_dir, f"dt={date_str}", f"hour={hour_str}")
            os.makedirs(part_dir, exist_ok=True)
            self._batch_seq += 1
            now_compact = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            ext = "json" if self.fmt == "json" else "csv"
            filename = f"events_{now_compact}_{self._batch_seq:05d}.{ext}"
            path = os.path.join(part_dir, filename)

            if self.fmt == "json":
                with open(path, "w") as f:
                    for event in events:
                        f.write(json.dumps(event) + "\n")
            else:
                with open(path, "w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=EVENT_FIELDS, restval="")
                    writer.writeheader()
                    for event in events:
                        writer.writerow(event)

            written_files.append(path)
        return written_files


class GroundTruthLogger:
    def __init__(self, output_path):
        self.output_path = output_path
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        self._fh = open(output_path, "w")
        self.counts = {
            "total_events": 0,
            "anomalies": 0,
            "defects": 0,
            "by_anomaly_type": {},
            "by_defect_type": {},
        }

    def log(self, event, anomaly_type=None, defect_type=None):
        self.counts["total_events"] += 1
        if anomaly_type:
            self.counts["anomalies"] += 1
            self.counts["by_anomaly_type"][anomaly_type] = self.counts["by_anomaly_type"].get(anomaly_type, 0) + 1
        if defect_type:
            self.counts["defects"] += 1
            self.counts["by_defect_type"][defect_type] = self.counts["by_defect_type"].get(defect_type, 0) + 1
        if anomaly_type or defect_type:
            record = {
                "bus_id": event.get("bus_id"),
                "route_id": event.get("route_id"),
                "timestamp": event.get("timestamp"),
                "anomaly_type": anomaly_type,
                "defect_type": defect_type,
            }
            self._fh.write(json.dumps(record) + "\n")

    def close(self):
        self._fh.close()

    def write_summary(self, summary_path, extra=None):
        summary = dict(self.counts)
        if extra:
            summary.update(extra)
        with open(summary_path, "w") as f:
            json.dump(summary, f, indent=2)
