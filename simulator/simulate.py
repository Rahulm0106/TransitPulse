"""CLI entrypoint for the telemetry simulator.

Usage:
    python -m simulator.simulate --duration-sec 120

Runs a min-heap scheduler where every bus independently fires its next event
after a random 5-15s (configurable) interval. Events are buffered and
flushed to date/hour-partitioned files every --batch-seconds, mimicking
periodic uploads to an S3 raw landing zone. --speed-factor compresses
simulated time into less wall-clock time (e.g. to generate a day of history
in minutes) while keeping event timestamps consistent with the compressed
virtual clock.
"""

import argparse
import heapq
import random
import time
from datetime import datetime, timedelta, timezone

from .fleet import build_fleet
from .injectors import inject_anomaly, inject_defect
from .writer import GroundTruthLogger, PartitionedWriter


def parse_args():
    p = argparse.ArgumentParser(description="TransitPulse telemetry simulator")
    p.add_argument("--duration-sec", type=float, default=120, help="Total simulated duration in seconds")
    p.add_argument("--min-interval", type=float, default=5.0, help="Min seconds between a bus's events")
    p.add_argument("--max-interval", type=float, default=15.0, help="Max seconds between a bus's events")
    p.add_argument("--anomaly-rate", type=float, default=0.02, help="Fraction of events with an injected anomaly")
    p.add_argument("--defect-rate", type=float, default=0.01, help="Fraction of events with an injected defect")
    p.add_argument("--num-buses", type=int, default=50)
    p.add_argument("--num-routes", type=int, default=10)
    p.add_argument("--output-dir", default="raw", help="Raw landing zone directory")
    p.add_argument("--ground-truth-dir", default="simulator/ground_truth")
    p.add_argument("--format", choices=["json", "csv"], default="json")
    p.add_argument("--batch-seconds", type=float, default=30.0, help="Real-time seconds between file flushes")
    p.add_argument("--speed-factor", type=float, default=1.0, help=">1 compresses simulated time (faster than real time)")
    p.add_argument("--seed", type=int, default=None)
    return p.parse_args()


def run(args):
    rng = random.Random(args.seed)
    buses, _routes = build_fleet(num_buses=args.num_buses, num_routes=args.num_routes, seed=args.seed)

    sim_start = datetime.now(timezone.utc)
    run_id = sim_start.strftime("%Y%m%dT%H%M%S")

    writer = PartitionedWriter(args.output_dir, fmt=args.format)
    gt_path = f"{args.ground_truth_dir.rstrip('/')}/ground_truth_{run_id}.jsonl"
    gt_logger = GroundTruthLogger(gt_path)

    # heap of (next_virtual_tick_sec, bus_index); stagger initial ticks so
    # buses don't all fire at once.
    heap = []
    for i in range(len(buses)):
        first_tick = rng.uniform(0, args.max_interval)
        heapq.heappush(heap, (first_tick, i))

    virtual_elapsed = 0.0
    real_start = time.monotonic()
    last_flush_real = real_start
    last_bus_timestamp = {}  # bus_id -> last emitted timestamp (iso str), for out_of_order defect anchoring
    last_tick_time = [0.0] * len(buses)  # virtual seconds of each bus's previous event, for distance calc

    print(f"[simulator] run_id={run_id} buses={len(buses)} routes={args.num_routes} "
          f"duration={args.duration_sec}s anomaly_rate={args.anomaly_rate} defect_rate={args.defect_rate} "
          f"speed_factor={args.speed_factor}")

    try:
        while heap and heap[0][0] < args.duration_sec:
            virtual_tick, bus_idx = heapq.heappop(heap)

            real_target = real_start + (virtual_tick / args.speed_factor)
            sleep_for = real_target - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)

            virtual_elapsed = virtual_tick
            virtual_now = sim_start + timedelta(seconds=virtual_elapsed)

            bus = buses[bus_idx]
            actual_interval = virtual_tick - last_tick_time[bus_idx]
            last_tick_time[bus_idx] = virtual_tick
            event = bus.step(interval_sec=actual_interval, rng=rng, now=virtual_now)

            anomaly_type = None
            defect_type = None
            events_to_write = [event]

            if rng.random() < args.anomaly_rate:
                event, anomaly_type = inject_anomaly(event, rng)
                events_to_write = [event]

            if rng.random() < args.defect_rate:
                last_ts = last_bus_timestamp.get(bus.bus_id)
                event, defect_type = inject_defect(event, rng, last_timestamp_for_bus=last_ts)
                if defect_type == "duplicate_event":
                    events_to_write = [event, dict(event)]
                else:
                    events_to_write = [event]

            for e in events_to_write:
                writer.add(e)
            gt_logger.log(event, anomaly_type=anomaly_type, defect_type=defect_type)
            last_bus_timestamp[bus.bus_id] = event.get("timestamp") or last_bus_timestamp.get(bus.bus_id)

            next_interval = rng.uniform(args.min_interval, args.max_interval)
            heapq.heappush(heap, (virtual_tick + next_interval, bus_idx))

            now_real = time.monotonic()
            if now_real - last_flush_real >= args.batch_seconds:
                written = writer.flush()
                last_flush_real = now_real
                if written:
                    print(f"[simulator] t={virtual_elapsed:6.1f}s wrote {len(written)} file(s), "
                          f"{gt_logger.counts['total_events']} events so far "
                          f"({gt_logger.counts['anomalies']} anomalies, {gt_logger.counts['defects']} defects)")
    except KeyboardInterrupt:
        print("\n[simulator] interrupted, flushing remaining buffer...")

    written = writer.flush()
    if written:
        print(f"[simulator] final flush: wrote {len(written)} file(s)")

    summary_path = f"{args.ground_truth_dir.rstrip('/')}/run_summary_{run_id}.json"
    gt_logger.write_summary(summary_path, extra={
        "run_id": run_id,
        "started_at": sim_start.isoformat(),
        "ended_at": datetime.now(timezone.utc).isoformat(),
        "config": vars(args),
    })
    gt_logger.close()

    print(f"[simulator] done. {gt_logger.counts['total_events']} events "
          f"({gt_logger.counts['anomalies']} anomalies, {gt_logger.counts['defects']} defects). "
          f"Ground truth: {gt_path}")


def main():
    args = parse_args()
    run(args)


if __name__ == "__main__":
    main()
