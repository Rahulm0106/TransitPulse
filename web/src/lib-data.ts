import { promises as fs } from "node:fs";
import path from "node:path";

export async function readData<T>(name: string): Promise<T> {
  "use cache";
  const file = path.join(process.cwd(), "public", "data", name);
  return JSON.parse(await fs.readFile(file, "utf8")) as T;
}

export type Meta = {
  generated_at: string;
  data_note: string;
  events: number;
  first_event: string;
  last_event: string;
  buses: number;
  flagged: number;
  delay_zones: number;
  model: { precision: number; recall: number; f1: number; contamination: number };
  route_map?: Record<string, { route: string; name: string }>;
  geometry_source?: string;
};

export type RoutesFile = {
  routes: {
    route_id: string;
    name?: string;
    typical_speed_mph: number;
    avg_slowdown_pct: number;
    hourly: { hour: string; events: number; avg_speed_all: number | null; avg_speed_clean: number | null; slowdown_pct: number | null; flagged: number }[];
  }[];
};

export type Vehicle = {
  bus_id: string; route_id: string; total_event_count: number; total_failed_count: number;
  sensor_failure_rate: number; total_estimated_downtime_minutes: number; last_seen_at: string | null;
};
export type Quality = {
  snapshots: { run_at: string; pipeline_freshness_minutes: number | null; raw_row_count: number; glue_quarantine_count: number; pct_missing_gps_events: number; ge_last_run_success: boolean | null; ge_validation_failure_count: number | null }[];
  quarantine_reasons: Record<string, number>;
  dbt: { generated_at?: string; statuses: Record<string, number>; tests: { id: string; kind: string; status: string }[] };
};
export type Anomaly = {
  bus_id: string; route_id: string; timestamp: string; speed_mph: number | null; implied_speed_mph: number | null;
  anomaly_score: number; is_true_anomaly: boolean | null; true_anomaly_type: string | null;
};
export type AnomaliesFile = {
  evaluation: {
    total_events: number; true_anomaly_count: number; chosen_contamination: number;
    metrics: { precision: number; recall: number; f1: number; true_positives: number; false_positives: number; false_negatives: number; true_negatives: number };
    recall_by_anomaly_type: Record<string, number>;
    contamination_sweep: { contamination: number; precision: number; recall: number; f1: number }[];
  };
  delay_model: { train_rows: number; holdout_rows: number; gbm: { mae: number; rmse: number }; naive_baseline: { mae: number; rmse: number }; gbm_beats_naive_mae: boolean };
  histogram: { lo: number; hi: number; normal: number; anomaly: number }[];
  flagged: Anomaly[];
};

export type RidershipRoute = {
  route_id: string; weekday_2019: number | null; weekday_2020: number | null; weekday_latest_12m: number | null;
  first_service_day: string; last_service_day: string; data_through: string; status: string; recovery_ratio: number | null;
};
export type Ridership = {
  annual: { year: number; total_rides: number; months_of_data: number; avg_rides_per_month: number; routes_reporting: number }[];
  monthly: { month: string; weekday?: number; saturday?: number; sunday_holiday?: number }[];
  routes: RidershipRoute[];
  status_counts: Record<string, number>;
  median_recovery: number; operating_routes: number; share_above_2019: number;
  day_type: { day_type: string; y2019: number; latest: number; ratio: number }[];
  data_through: string; rows: number; source: string;
};
