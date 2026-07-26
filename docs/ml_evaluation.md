# ML Evaluation

Two models, both evaluated against real baselines rather than "it runs":

1. **Isolation Forest anomaly detector** (`ml/anomaly_detection.py`) —
   required. Scored against the simulator's own ground-truth anomaly log.
2. **Gradient Boosted delay predictor** (`ml/delay_prediction.py`) —
   optional/bonus per the project plan, included anyway. Scored against
   a naive historical-average baseline.

Numbers below are from one real run against ~40k events / 40 simulated
hours (see "Reproducing this evaluation" for exact parameters).

## 1. Isolation Forest anomaly detector

### Setup

Trained **unsupervised** — `.fit()` never sees ground truth, only the
engineered features below. Ground truth (Phase 1's
`simulator/ground_truth/*.jsonl`) is joined in afterward, purely to
score the model's flags.

Features, engineered from consecutive same-bus events (see
`ml/anomaly_detection.py` module docstring for the full rationale):

| Feature | Targets |
|---|---|
| `speed_mph` | the reported instrument reading |
| `gps_delta_km`, `implied_speed_mph` | actual GPS displacement and the speed it implies — independent of the reported field |
| `speed_discrepancy` = \|reported − implied\| | `impossible_speed` and `gps_jump`, from opposite directions |
| `seconds_since_prev_event` | `stale_timestamp` (implausible, sometimes negative, gaps) |
| `sensor_status_failed`, `sensor_status_changed` | `sensor_dropout` |

No feature scaling — Isolation Forest is tree-based, so it's invariant
to monotonic scaling, unlike distance-based methods.

`contamination` (IsolationForest's expected-outlier-fraction
hyperparameter) was swept rather than guessed:

| contamination | precision | recall | F1 |
|---|---|---|---|
| 0.01 | 0.580 | 0.117 | 0.194 |
| 0.02 | 0.629 | 0.253 | 0.361 |
| **0.05** | **0.722** | **0.725** | **0.723** ← chosen (best F1) |
| 0.10 | 0.438 | 0.879 | 0.584 |
| 0.15 | 0.307 | 0.927 | 0.462 |

The chosen contamination (0.05) also happens to match the true anomaly
rate in this run (1,978 / 39,740 ≈ 4.98%) — sensible, since contamination
is meant to be an estimate of exactly that. In a real deployment without
ground truth, you'd estimate it from historical anomaly/quarantine rates
rather than getting to pick the value that matches the answer key; the
sweep above is what that calibration uncertainty actually costs you in
precision/recall.

### Results: precision=0.722, recall=0.725, F1=0.723

Neither near 0% — the features are doing real work, not just noise.

### Recall by anomaly type — and why one type is much weaker

| Type | Recall |
|---|---|
| `sensor_dropout` | 0.994 |
| `gps_jump` | 0.851 |
| `impossible_speed` | 0.759 |
| `stale_timestamp` | **0.248** |

**Why `stale_timestamp` is caught far less often, in one sentence**:
it's the only anomaly type that changes an event's *sort position* —
rewinding the timestamp by 10-60 minutes moves the row earlier in that
bus's chronological sequence, so `seconds_since_prev_event` and
`gps_delta_km` end up computed against whichever *other* real event now
happens to sort next to it, which is frequently a coincidentally
plausible neighbor rather than a reliably extreme value — unlike the
other three types, whose signal (huge speed discrepancy, huge spatial
jump, a direct `sensor_status='failed'` flag) is *always* present and
extreme regardless of sort order.

## 2. Gradient Boosted delay predictor (bonus)

### Setup

`marts.fact_route_performance` is per (route, calendar date) — too
coarse for a time-of-day feature or a genuine time-based holdout within
a demo session that typically spans well under 24 hours. This script
computes its own hourly aggregate directly from `raw.raw_vehicle_events`
instead of adding a new dbt model only this bonus script would use.

Leakage discipline (see module docstring for full detail):
- Train/holdout split is strictly chronological — 294 hourly rows before
  the cutoff, 110 rows strictly after it, never shuffled.
- The free-flow baseline (this route's own 90th-percentile speed, same
  methodology as Phase 6) is fit on the **training partition only**,
  then applied unchanged to holdout — fitting it on the full dataset
  would leak future information into every row's target.
- The naive baseline feature (expanding historical average) only ever
  looks at strictly earlier hours for that route.

### Results: the naive baseline wins

| | MAE | RMSE |
|---|---|---|
| GBM | 0.0660 | 0.0776 |
| Naive (historical average) | **0.0610** | **0.0708** |

The Gradient Boosted model does **not** beat the naive baseline on
either metric.

### Why — and what the feature importances reveal

```
hour_of_day:                        0.265
historical_avg_speed_mph:           0.516
route_id (all dummies combined):    0.219
```

`hour_of_day` shows substantial importance (26.5%) despite the simulator
having **no actual time-of-day effect** — speed is `base_speed_mph`
(fixed per bus) plus per-tick Gaussian noise, with zero dependence on
wall-clock hour (documented in `docs/simulator.md`'s known limitations).
With only 294 training rows, the GBM had enough flexibility to fit
*apparent* hour-of-day patterns that arose from sampling noise in this
particular training window — patterns that, having no real cause, don't
hold on the holdout set. That's a textbook overfitting signature, and
it's the direct explanation for the result above: the naive baseline
can't overfit (it's just an average), so it wasn't paying that price;
the GBM's extra flexibility bought it noise-fitting instead of signal.

**This is the honest, correct outcome for this dataset, not a bug to
fix.** Forcing a "GBM wins" result — by removing `hour_of_day`, adding
more estimators, or generating enough data to wash out the noise —
would misrepresent what a genuinely temporal-signal-free process should
look like. The real finding is that a simple historical average is
already close to optimal when the generating process has no true
seasonal or route-position-dependent structure beyond persistence, and a
more flexible model doesn't get to skip proving that on held-out data
just because it's more sophisticated.

## Known limitations

- **Trained and evaluated entirely on synthetic data.** Real GPS/AVL
  feeds have measurement noise, multipath/urban-canyon GPS error, and
  genuine diurnal/spatial traffic patterns this simulator doesn't model
  (see `docs/simulator.md` and `docs/geospatial.md` for the same
  limitation surfacing in Phases 1 and 6). Neither model's performance
  here should be taken as a claim about real-world AVL anomaly detection
  or delay prediction — only as evidence the methodology and evaluation
  discipline (unsupervised training, leak-free time splits, sweeping
  rather than guessing hyperparameters) are sound.
- **No drift testing.** Both models were fit and evaluated on a single
  contiguous window; neither was tested against a distribution shift
  (e.g. a route change, a fleet composition change, a sensor firmware
  update) that a real production deployment would eventually see.
- **`stale_timestamp` recall (0.248) is a real, known gap**, not
  swept under the rug — see the explanation above. A production
  system would likely need a dedicated out-of-order/backdated-timestamp
  check (arguably closer to Great Expectations' domain than an ML
  model's) rather than expecting Isolation Forest to catch it reliably
  through indirect features.
- **The delay predictor's 294/110 train/holdout split is small.** A
  longer-running deployment would have more hourly buckets and could
  more conclusively distinguish "no real signal beyond persistence"
  from "not enough data to find the signal" — this evaluation can't
  fully rule out the latter, though the feature-importance analysis
  above is suggestive of the former.

## Reproducing this evaluation

```bash
python3 -m simulator.simulate --duration-sec 144000 --min-interval 120 --max-interval 240 \
  --anomaly-rate 0.05 --defect-rate 0.01 --speed-factor 400 --batch-seconds 30 --seed 42424242
# push through the pipeline (Airflow DAG, or manually: glue_job -> load_to_warehouse)
python -m ml.anomaly_detection
python -m ml.delay_prediction
```

The wide event interval (2-4 min instead of the simulator's 5-15s
default) deliberately trades event density for time coverage: 40
simulated hours at the default interval would be several hundred
thousand events, far more than needed for either evaluation, and slow to
push through the pipeline. Full evaluation summaries (all contamination
sweep results, exact confusion matrix counts, exact feature importances)
are written to `ml/results/*.json` on every run.
