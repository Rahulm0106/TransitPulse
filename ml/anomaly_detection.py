"""Isolation Forest anomaly detector, evaluated against the simulator's
own ground-truth anomaly log (Phase 1) — precision/recall/F1, not just
"it runs."

Trains UNSUPERVISED: the model's .fit() never sees ground truth, only
the engineered features below. Ground truth is joined in afterward,
purely to score the model's flags — using labels during fitting would
defeat the point of testing an anomaly detector against data it wasn't
told the answers for.

Features, engineered from consecutive same-bus events:
  - speed_mph: the reported instrument reading.
  - gps_delta_km / implied_speed_mph: actual GPS displacement and the
    speed it implies — independent of the reported speed_mph field.
  - speed_discrepancy = |reported - implied|: directly targets
    impossible_speed (reported wildly exceeds implied, since that
    anomaly only overwrites the speed_mph field, not lat/lon — see
    simulator/injectors.py) and gps_jump (implied wildly exceeds
    reported, for the opposite reason).
  - seconds_since_prev_event: targets stale_timestamp (implausible gaps,
    including negative ones).
  - sensor_status_failed / sensor_status_changed: targets sensor_dropout.

Isolation Forest is tree-based, so it's naturally invariant to monotonic
feature scaling — no StandardScaler needed here, unlike distance-based
methods.

Two modes, chosen automatically based on whether ground truth is found:
  - Evaluation mode (ground truth present): sweeps contamination, reports
    precision/recall/F1, writes a full evaluation summary.
  - Production mode (no ground truth): flags with a fixed contamination
    prior (DEFAULT_CONTAMINATION) instead of refusing to run — a real
    deployment never has ground truth to sweep against; it only exists
    here because this is a synthetic demo. Always writes flagged results
    to ml.anomaly_flags either way, since that's what Grafana's Fleet
    Operations dashboard (Phase 8) reads.

See docs/ml_evaluation.md for full methodology, metrics, and honest
limitations.

Usage:
    python -m ml.anomaly_detection [--ground-truth-dir simulator/ground_truth]
"""

import argparse
import glob
import json
import math
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
from sqlalchemy import create_engine, text

DDL_PATH = os.path.join(os.path.dirname(__file__), "sql", "anomaly_flags.sql")
RESULT_PATH = os.path.join(os.path.dirname(__file__), "results", "anomaly_detection_evaluation.json")
DEFAULT_GROUND_TRUTH_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "simulator", "ground_truth"
)

EARTH_RADIUS_KM = 6371.0088
FEATURE_COLUMNS = [
    "speed_mph", "gps_delta_km", "seconds_since_prev_event",
    "implied_speed_mph", "speed_discrepancy",
    "sensor_status_failed", "sensor_status_changed",
]
CONTAMINATION_SWEEP = [0.01, 0.02, 0.05, 0.10, 0.15]
# Matches the simulator's own default --anomaly-rate — used only when no
# ground truth is available to sweep/evaluate against (see main()).
DEFAULT_CONTAMINATION = 0.02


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
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def load_raw_events(engine):
    query = """
        SELECT bus_id, route_id, latitude, longitude, speed_mph,
               "timestamp", sensor_status
        FROM raw.raw_vehicle_events
        ORDER BY bus_id, "timestamp"
    """
    return pd.read_sql(query, engine)


def engineer_features(df):
    df = df.sort_values(["bus_id", "timestamp"]).reset_index(drop=True)
    grouped = df.groupby("bus_id", sort=False)

    df["prev_latitude"] = grouped["latitude"].shift(1)
    df["prev_longitude"] = grouped["longitude"].shift(1)
    df["prev_timestamp"] = grouped["timestamp"].shift(1)
    df["prev_sensor_status"] = grouped["sensor_status"].shift(1)

    df = df.dropna(subset=["prev_latitude", "prev_longitude", "prev_timestamp"]).reset_index(drop=True)

    df["gps_delta_km"] = haversine_km(
        df["prev_latitude"].values, df["prev_longitude"].values,
        df["latitude"].values, df["longitude"].values,
    )
    df["seconds_since_prev_event"] = (df["timestamp"] - df["prev_timestamp"]).dt.total_seconds()

    elapsed_hours = df["seconds_since_prev_event"].abs().clip(lower=1) / 3600.0
    df["implied_speed_mph"] = (df["gps_delta_km"] / elapsed_hours) / 1.60934
    df["speed_discrepancy"] = (df["speed_mph"] - df["implied_speed_mph"]).abs()

    df["sensor_status_failed"] = (df["sensor_status"] == "failed").astype(int)
    df["sensor_status_changed"] = (df["sensor_status"] != df["prev_sensor_status"]).astype(int)

    return df


def load_ground_truth(ground_truth_dir):
    records = []
    for path in glob.glob(os.path.join(ground_truth_dir, "ground_truth_*.jsonl")):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                records.append(json.loads(line))
    if not records:
        return pd.DataFrame(columns=["bus_id", "timestamp", "anomaly_type"])
    gt = pd.DataFrame(records)
    gt = gt[gt["anomaly_type"].notna()][["bus_id", "timestamp", "anomaly_type"]]
    gt["timestamp"] = pd.to_datetime(gt["timestamp"], utc=True)
    return gt.rename(columns={"anomaly_type": "true_anomaly_type"})


def attach_labels(df, ground_truth_df):
    df = df.merge(ground_truth_df, on=["bus_id", "timestamp"], how="left")
    df["is_true_anomaly"] = df["true_anomaly_type"].notna().astype(int)
    return df


def run_isolation_forest(df, contamination):
    model = IsolationForest(n_estimators=200, contamination=contamination, random_state=42)
    X = df[FEATURE_COLUMNS].values
    model.fit(X)
    raw_pred = model.predict(X)     # 1 = inlier, -1 = outlier
    scores = model.score_samples(X)  # higher = more normal

    is_flagged = (raw_pred == -1).astype(int)
    anomaly_score = -scores          # higher = more anomalous (more intuitive)
    return is_flagged, anomaly_score


def score(y_true, y_pred):
    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    f1 = f1_score(y_true, y_pred, zero_division=0)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "precision": precision, "recall": recall, "f1": f1,
        "true_positives": int(tp), "false_positives": int(fp),
        "false_negatives": int(fn), "true_negatives": int(tn),
    }


def write_to_postgres(engine, df):
    cols = [
        "bus_id", "route_id", "timestamp", "speed_mph", "gps_delta_km",
        "implied_speed_mph", "speed_discrepancy", "seconds_since_prev_event",
        "sensor_status_failed", "sensor_status_changed", "anomaly_score",
        "is_flagged", "is_true_anomaly", "true_anomaly_type",
    ]
    out = df[cols].copy()
    out["is_flagged"] = out["is_flagged"].astype(bool)
    # Nullable boolean dtype, not plain bool: is_true_anomaly is genuinely
    # None/unknown in production mode (no ground truth available), and
    # bool(None) silently becoming False would misrepresent "unknown" as
    # "confirmed not a true anomaly."
    out["is_true_anomaly"] = out["is_true_anomaly"].astype("boolean")
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE ml.anomaly_flags"))
    out.to_sql("anomaly_flags", engine, schema="ml", if_exists="append", index=False)


def main():
    parser = argparse.ArgumentParser(description="Isolation Forest anomaly detector, evaluated against ground truth")
    parser.add_argument("--ground-truth-dir", default=DEFAULT_GROUND_TRUTH_DIR)
    args = parser.parse_args()

    engine = get_engine()
    ensure_schema(engine)

    raw_df = load_raw_events(engine)
    if raw_df.empty:
        print("No raw events found in raw.raw_vehicle_events — run the pipeline first.")
        return

    df = engineer_features(raw_df)
    ground_truth_df = load_ground_truth(args.ground_truth_dir)

    if ground_truth_df.empty:
        # Production mode: a real deployment never has ground truth — it
        # only exists here because this is a synthetic demo. Flag with a
        # fixed, documented contamination prior (matching the simulator's
        # own default anomaly rate) instead of refusing to run at all.
        print(f"No ground truth found under {args.ground_truth_dir} (0 anomalies in this batch, or the "
              f"ground truth file wasn't kept) — flagging with contamination={DEFAULT_CONTAMINATION} "
              f"(the simulator's own default anomaly rate) instead of evaluating precision/recall.")
        df["is_true_anomaly"] = None
        df["true_anomaly_type"] = None
        is_flagged, anomaly_score = run_isolation_forest(df, contamination=DEFAULT_CONTAMINATION)
        df["is_flagged"] = is_flagged
        df["anomaly_score"] = anomaly_score
        write_to_postgres(engine, df)
        print(f"Flagged {int(is_flagged.sum())}/{len(df)} events. Wrote to ml.anomaly_flags. "
              f"No evaluation summary written (no ground truth).")
        return

    df = attach_labels(df, ground_truth_df)
    y_true = df["is_true_anomaly"].values
    true_rate = y_true.mean()
    print(f"{len(df)} events with features, {int(y_true.sum())} true anomalies ({true_rate:.2%})")

    sweep_results = []
    for c in CONTAMINATION_SWEEP:
        is_flagged, anomaly_score = run_isolation_forest(df, contamination=c)
        metrics = score(y_true, is_flagged)
        metrics["contamination"] = c
        sweep_results.append(metrics)

    best = max(sweep_results, key=lambda m: m["f1"])
    chosen_contamination = best["contamination"]
    print(f"\nContamination sweep (best F1 at contamination={chosen_contamination}):")
    for m in sweep_results:
        marker = " <-- chosen" if m["contamination"] == chosen_contamination else ""
        print(f"  contamination={m['contamination']:.2f}  precision={m['precision']:.3f}  "
              f"recall={m['recall']:.3f}  f1={m['f1']:.3f}{marker}")

    is_flagged, anomaly_score = run_isolation_forest(df, contamination=chosen_contamination)
    df["is_flagged"] = is_flagged
    df["anomaly_score"] = anomaly_score
    final_metrics = score(y_true, is_flagged)

    recall_by_type = (
        df[df["is_true_anomaly"] == 1]
        .groupby("true_anomaly_type")["is_flagged"]
        .mean()
        .round(3)
        .to_dict()
    )

    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "total_events": len(df),
        "true_anomaly_count": int(y_true.sum()),
        "true_anomaly_rate": round(float(true_rate), 4),
        "chosen_contamination": chosen_contamination,
        "metrics": final_metrics,
        "recall_by_anomaly_type": recall_by_type,
        "contamination_sweep": sweep_results,
    }

    os.makedirs(os.path.dirname(RESULT_PATH), exist_ok=True)
    with open(RESULT_PATH, "w") as f:
        json.dump(summary, f, indent=2, default=str)

    write_to_postgres(engine, df)

    print(f"\nChosen model (contamination={chosen_contamination}): "
          f"precision={final_metrics['precision']:.3f}  recall={final_metrics['recall']:.3f}  "
          f"f1={final_metrics['f1']:.3f}")
    print(f"Recall by anomaly type: {recall_by_type}")
    print(f"Wrote evaluation summary to {RESULT_PATH}")
    print(f"Wrote {len(df)} flagged rows to ml.anomaly_flags")


if __name__ == "__main__":
    main()
