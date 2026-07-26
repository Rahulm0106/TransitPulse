"""Gradient Boosted delay predictor (bonus/optional per the project plan)
using time-of-day, route, and historical-average features — evaluated
against a naive "predict the recent historical average" baseline via
MAE/RMSE, on a strictly chronological train/holdout split.

Why hourly grain, computed here rather than reusing
marts.fact_route_performance: that mart is per (route_id, calendar_date)
— daily grain, too coarse for a meaningful time-of-day feature, and this
project's demo data typically spans well under 24 hours, so a
daily-grain table can't support a genuine time-based holdout (there's
nothing to hold out). This script computes its own hourly aggregate
directly from raw.raw_vehicle_events, rather than adding a new dbt model
that only this bonus script would use.

Leakage discipline:
  - The train/holdout split is strictly chronological (holdout is later
    in time than every training row) — never shuffled.
  - route_baseline_speed_mph (this route's free-flow reference, same
    methodology as Phase 6: 90th percentile of speed) is computed using
    ONLY the training partition, then applied unchanged to both train
    and holdout — computing it from the full dataset (including holdout)
    would leak future information into every row's target, even though
    it's "just" a per-route constant.
  - historical_avg_speed_mph is an expanding mean over strictly earlier
    hour-buckets for that route — leak-free by construction regardless
    of the train/holdout boundary.

Usage:
    python -m ml.delay_prediction
"""

import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

RESULT_PATH = os.path.join(os.path.dirname(__file__), "results", "delay_prediction_evaluation.json")
HOLDOUT_FRACTION = 0.25
BASELINE_PERCENTILE = 0.90


def get_engine():
    from sqlalchemy import create_engine
    host = os.environ.get("WAREHOUSE_HOST", "localhost")
    port = os.environ.get("WAREHOUSE_PORT", "5434")
    db = os.environ.get("WAREHOUSE_DB", "transitpulse")
    user = os.environ.get("WAREHOUSE_USER", "transitpulse")
    password = os.environ.get("WAREHOUSE_PASSWORD", "transitpulse")
    return create_engine(f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}")


def load_hourly_aggregates(engine):
    query = """
        SELECT
            route_id,
            date_trunc('hour', "timestamp") AS hour_bucket,
            avg(speed_mph) AS avg_speed_mph,
            count(*) AS event_count
        FROM raw.raw_vehicle_events
        GROUP BY 1, 2
        ORDER BY route_id, hour_bucket
    """
    df = pd.read_sql(query, engine)
    df["hour_bucket"] = pd.to_datetime(df["hour_bucket"], utc=True)
    return df


def chronological_split(df, holdout_fraction):
    cutoff = df["hour_bucket"].quantile(1 - holdout_fraction)
    train = df[df["hour_bucket"] < cutoff].copy()
    holdout = df[df["hour_bucket"] >= cutoff].copy()
    return train, holdout, cutoff


def compute_route_baselines(train_df):
    """This route's free-flow reference, fit on TRAIN ONLY — see module
    docstring for why fitting this on the full dataset would leak."""
    return train_df.groupby("route_id")["avg_speed_mph"].quantile(BASELINE_PERCENTILE)


def add_target_and_features(df, route_baselines):
    df = df.copy()
    df["route_baseline_speed_mph"] = df["route_id"].map(route_baselines)
    df["delay_pct"] = (
        (df["route_baseline_speed_mph"] - df["avg_speed_mph"]).clip(lower=0)
        / df["route_baseline_speed_mph"]
    )
    df["hour_of_day"] = df["hour_bucket"].dt.hour

    # Expanding mean over strictly earlier buckets for that route —
    # leak-free regardless of train/holdout boundary (see module docstring).
    df = df.sort_values(["route_id", "hour_bucket"])
    df["historical_avg_speed_mph"] = (
        df.groupby("route_id")["avg_speed_mph"]
        .apply(lambda s: s.shift(1).expanding().mean())
        .reset_index(level=0, drop=True)
    )
    df["historical_avg_delay_pct"] = (
        (df["route_baseline_speed_mph"] - df["historical_avg_speed_mph"]).clip(lower=0)
        / df["route_baseline_speed_mph"]
    )
    return df.dropna(subset=["historical_avg_speed_mph"]).reset_index(drop=True)


def build_feature_matrix(df):
    route_dummies = pd.get_dummies(df["route_id"], prefix="route")
    X = pd.concat(
        [df[["hour_of_day", "historical_avg_speed_mph"]], route_dummies],
        axis=1,
    )
    return X


def rmse(y_true, y_pred):
    return mean_squared_error(y_true, y_pred) ** 0.5


def main():
    engine = get_engine()
    hourly_df = load_hourly_aggregates(engine)
    if hourly_df.empty:
        print("No raw events found in raw.raw_vehicle_events — run the pipeline first.")
        return

    n_hours = hourly_df["hour_bucket"].nunique()
    if n_hours < 8:
        print(f"Only {n_hours} distinct hour buckets found — too little time coverage for a "
              f"meaningful chronological holdout. Generate a longer-duration simulator run first "
              f"(see docs/ml_evaluation.md for the parameters used to produce this evaluation).")
        return

    train_raw, holdout_raw, cutoff = chronological_split(hourly_df, HOLDOUT_FRACTION)
    route_baselines = compute_route_baselines(train_raw)

    full_df = add_target_and_features(hourly_df, route_baselines)
    train_df = full_df[full_df["hour_bucket"] < cutoff]
    holdout_df = full_df[full_df["hour_bucket"] >= cutoff]

    if len(train_df) < 20 or len(holdout_df) < 5:
        print(f"Too few rows after feature engineering (train={len(train_df)}, holdout={len(holdout_df)}) "
              f"for a meaningful evaluation.")
        return

    X_train = build_feature_matrix(train_df)
    X_holdout = build_feature_matrix(holdout_df).reindex(columns=X_train.columns, fill_value=0)
    y_train = train_df["delay_pct"].values
    y_holdout = holdout_df["delay_pct"].values

    model = GradientBoostingRegressor(n_estimators=100, max_depth=3, learning_rate=0.1, random_state=42)
    model.fit(X_train, y_train)
    gbm_pred = model.predict(X_holdout)

    naive_pred = holdout_df["historical_avg_delay_pct"].values

    gbm_mae = mean_absolute_error(y_holdout, gbm_pred)
    gbm_rmse = rmse(y_holdout, gbm_pred)
    naive_mae = mean_absolute_error(y_holdout, naive_pred)
    naive_rmse = rmse(y_holdout, naive_pred)

    feature_importances = dict(zip(X_train.columns, model.feature_importances_.round(4)))
    # Collapse one-hot route columns into a single aggregate importance for readability
    route_importance = sum(v for k, v in feature_importances.items() if k.startswith("route_"))
    feature_importances_summary = {
        "hour_of_day": feature_importances.get("hour_of_day", 0.0),
        "historical_avg_speed_mph": feature_importances.get("historical_avg_speed_mph", 0.0),
        "route_id (all dummies combined)": round(route_importance, 4),
    }

    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "n_hours_total": int(n_hours),
        "train_rows": len(train_df),
        "holdout_rows": len(holdout_df),
        "holdout_start": str(cutoff),
        "gbm": {"mae": round(gbm_mae, 4), "rmse": round(gbm_rmse, 4)},
        "naive_baseline": {"mae": round(naive_mae, 4), "rmse": round(naive_rmse, 4)},
        "gbm_beats_naive_mae": bool(gbm_mae < naive_mae),
        "gbm_beats_naive_rmse": bool(gbm_rmse < naive_rmse),
        "feature_importances": feature_importances_summary,
    }

    os.makedirs(os.path.dirname(RESULT_PATH), exist_ok=True)
    with open(RESULT_PATH, "w") as f:
        json.dump(summary, f, indent=2, default=str)

    print(f"Train: {len(train_df)} hourly rows before {cutoff}. Holdout: {len(holdout_df)} rows after.")
    print(f"GBM        MAE={gbm_mae:.4f}  RMSE={gbm_rmse:.4f}")
    print(f"Naive (historical avg)  MAE={naive_mae:.4f}  RMSE={naive_rmse:.4f}")
    print(f"GBM beats naive baseline: MAE={summary['gbm_beats_naive_mae']}  RMSE={summary['gbm_beats_naive_rmse']}")
    print(f"Feature importances: {feature_importances_summary}")
    print(f"Wrote evaluation summary to {RESULT_PATH}")


if __name__ == "__main__":
    main()
