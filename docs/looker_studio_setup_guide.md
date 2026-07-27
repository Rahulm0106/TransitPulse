# Looker Studio Setup Guide (Step by Step)

This is the manual half of Phase 9 — Looker Studio is a UI tool, there's
no CLI/API for me to drive it with, so this doc is your click-by-click
instructions. Budget **45-60 minutes** for a first pass.

**Goal:** one dashboard, built to the standard a BI lead would actually
ship — not four disconnected charts, but a page that answers "should I
be worried, and about what" in the first five seconds, with drill-down
available for anyone who wants to dig in.

---

## Step 0: Make your database reachable

Looker Studio runs on Google's servers — it cannot see `localhost` on
your laptop. Your Postgres is running in Docker, mapped to
`localhost:5434`, which Google can't reach directly. Pick one:

### Option A — ngrok tunnel (fastest *if* it works for you — see caveat)

1. Install ngrok if you don't have it: `brew install ngrok` (Mac).
2. Sign up for a free ngrok account at ngrok.com and run
   `ngrok config add-authtoken <your-token>` once (shown on their
   dashboard after signup).
3. Expose Postgres's port:
   ```bash
   ngrok tcp 5434
   ```
4. ngrok prints a forwarding address like `tcp://0.tcp.ngrok.io:18452`.
   That's `HOST=0.tcp.ngrok.io`, `PORT=18452` — you'll use these in Step
   1 instead of `localhost`/`5434`.
5. **Leave the `ngrok tcp 5434` command running** in its own terminal
   window for as long as you want Looker Studio to be able to refresh
   data. Closing it breaks the connection (Looker Studio will just show
   stale/cached data, not crash — reopen the tunnel and it reconnects).
6. When you're done for good, `Ctrl+C` the tunnel. This was only ever
   exposing your local demo database with local-only credentials
   (`transitpulse`/`transitpulse` from `.env`) — still worth not leaving
   it open indefinitely.

> **Caveat, found the hard way**: as of this writing, ngrok's free tier
> requires a verified card on file (not charged — anti-abuse
> verification, see https://dashboard.ngrok.com/settings#id-verification)
> before it'll start *any* TCP tunnel, even with a valid authtoken
> configured. Without that, step 3 fails immediately with
> `ERR_NGROK_8013`. If you don't want to add a card, skip straight to
> Option B below — it needs nothing beyond what you already have.

### Option B — CSV export + Google Sheets (no external account needed, static snapshot)

Use this if you don't want to add a card to ngrok, or want a dashboard
that doesn't depend on your laptop being on and a tunnel staying open.

1. Run each of the 4 queries in `dashboards/looker_studio_source_queries.sql`
   and export the result as CSV:
   ```bash
   docker exec transitpulse_postgres psql -U transitpulse -d transitpulse \
     -c "\copy (<paste one query here>) TO STDOUT WITH CSV HEADER" > route_performance.csv
   ```
   Repeat for all 4 queries (`vehicle_health.csv`, `delay_hotspots.csv`,
   `data_quality.csv`). **Already done for you** — 4 CSVs
   (`route_performance.csv`, `vehicle_health.csv`, `delay_hotspots.csv`,
   `data_quality.csv`) were generated from live data and sent directly to
   you in this chat; re-run the export only when you want a fresher
   snapshot later.
2. Upload each CSV as its own tab in a new Google Sheet (File → Import →
   Upload, "Insert as new sheet", once per CSV).
3. In Step 1 below, use the "Google Sheets" connector instead of
   "PostgreSQL", pointing at each tab.
4. Downside: this is a frozen snapshot. To refresh, re-run the exports
   and re-upload. Fine for a portfolio piece that doesn't need to look
   "live."

The rest of this guide assumes **Option A** (PostgreSQL connector); if
you used Option B, the field names are identical, just substitute
"select the Sheets tab" wherever it says "paste the SQL query."

---

## Step 1: Create the 4 data sources

Go to [lookerstudio.google.com](https://lookerstudio.google.com) → **Create → Data source**.

For each of the 4 queries in `dashboards/looker_studio_source_queries.sql`:

1. Search for and select the **PostgreSQL** connector.
2. Enter connection details:
   - **Host**: your ngrok host (e.g. `0.tcp.ngrok.io`)
   - **Port**: your ngrok port (e.g. `18452`)
   - **Database**: `transitpulse`
   - **Username**: `transitpulse`
   - **Password**: `transitpulse`
3. Click **Authenticate**, then choose **Custom Query** (not "Table").
4. Paste in **one** of the 4 queries from the SQL file.
5. Click **Connect**, then rename the data source at the top (click the
   default name) to something clear:
   - `TP - Route Performance`
   - `TP - Vehicle Health`
   - `TP - Delay Hotspots`
   - `TP - Data Quality`
6. Click **Create Report** (or if building into an existing report,
   **Add to Report**) — do this for all 4 before moving on.

You should end up with 4 separate data sources, one per query.

---

## Step 2: Build the dashboard

This is the actual BI design — 4 pages, each answering one question, in
order from "should I worry" to "why." Don't put everything on one page;
a wall of charts is not insight, it's noise.

### Page 1 — Executive Overview

*Question this page answers: "Is the fleet healthy right now, and
where's the biggest problem?"*

1. **Add a Report-level Date Range Control** (top of the page, applies
   to everything below): Insert → Date Range Control. Bind it to the
   `event_date` field from `TP - Route Performance`.
2. **KPI scorecard row** (4 scorecards side by side, top of page):
   - Insert → Scorecard → data source `TP - Route Performance`,
     metric = `delay_pct`, aggregation = **Average**. Title: "Avg Fleet
     Delay". Set a **conditional formatting rule** (in the scorecard's
     Style tab): green if < 20, yellow if 20-40, red if > 40 — this
     matches the same thresholds used in `performance_status` and in the
     Grafana ops dashboard (Phase 8), so the two stay consistent.
   - Insert → Scorecard → data source `TP - Vehicle Health`, metric =
     record count filtered to `health_status = "At Risk"` (add a filter
     on the scorecard: `health_status` Contains `At Risk`). Title:
     "Buses At Risk".
   - Insert → Scorecard → data source `TP - Route Performance`, metric =
     distinct count of `route_id`. Title: "Routes Monitored".
   - Insert → Scorecard → data source `TP - Data Quality`, dimension =
     `data_confidence_rating`, sorted to show the latest row only (add a
     filter: this is a text field, so use a **Table** with 1 row instead
     of a Scorecard if Looker Studio complains about aggregating text —
     see the note at the end of this section). Title: "Data Confidence".
3. **Route performance bar chart** (main panel, full width): Insert →
   Bar chart → data source `TP - Route Performance`. Dimension =
   `route_id`, Metric = `delay_pct`, sort descending. In Style, set
   **Color by dimension** = `performance_status` (this makes On
   Time/Minor Delay/Major Delay render in 3 distinct colors
   automatically — go to Style → Series → set the 3 category colors to
   green/yellow/red to match the scorecard thresholds above).
4. **One-line takeaway text box** below the chart: Insert → Text box.
   Manually write a sentence like *"R01 and R03 are running 40%+ slower
   than their own typical speed — see the Fleet Health page for whether
   that's a vehicle issue or a traffic issue."* A real BI lead always
   pairs a chart with a sentence telling the reader what to conclude from
   it — don't make them guess.

> **Note on the text-field scorecard**: Looker Studio's Scorecard
> component wants a numeric metric, not a text dimension. For "Data
> Confidence" specifically, either (a) use a **Table** chart with just
> the `data_confidence_rating` field and 1 row (sort by `run_at`
> descending, limit 1), or (b) add a numeric `CASE WHEN` version of the
> same logic as a calculated field in Looker Studio (Resource → Manage
> added data sources → edit `TP - Data Quality` → Add a field) if you
> want it to render as a true scorecard with color.

### Page 2 — Route Performance Detail

*Question: "Which specific routes need attention, and how are they
trending?"*

1. **Table**: data source `TP - Route Performance`, all fields, sorted
   by `delay_pct` descending. Add conditional formatting on the
   `performance_status` column (Style → Conditional formatting → text
   color/background by matching value).
2. **Time series** (if your data spans more than one day — see caveat
   below): Insert → Time series chart, dimension = `event_date`, metric
   = `delay_pct`, breakdown dimension = `route_id`. This is the panel
   that becomes genuinely useful once the pipeline's been running for a
   week+; with a single-day snapshot it'll just show one point per route,
   which is expected, not broken.
3. **Filter control**: Insert → Filter control → field `route_id` — lets
   a viewer isolate one route across every chart on the page.

### Page 3 — Fleet Health

*Question: "Which buses need a mechanic?"*

1. **Donut chart**: data source `TP - Vehicle Health`, dimension =
   `health_status`, metric = record count. Set colors to match
   green/yellow/red convention again.
2. **Table**: data source `TP - Vehicle Health`, sorted by
   `sensor_failure_rate_pct` descending, conditional formatting on
   `health_status`.
3. **Bar chart**: top 10 buses by `sensor_failure_rate_pct` (Style →
   apply a row limit of 10 in the chart's Data tab).
4. **Filter control**: `route_id`, so a viewer can jump from "R01 looks
   bad on Page 1" to "which specific bus on R01."

### Page 4 — Delay Hotspot Map

*Question: "Where, physically, is the slowdown?"*

1. **Geo bubble map**: Insert → Google Maps (bubble map). Data source
   `TP - Delay Hotspots`. Location dimension: you'll need to combine
   `latitude`/`longitude` — Looker Studio's Google Maps chart accepts
   separate Latitude/Longitude fields directly in the chart's Setup tab
   (look for "Latitude" and "Longitude" fields once you pick "Bubble
   map" and set Location type to "Latitude, Longitude"). Size = 
   `delay_score`. Color = `delay_band` (set red/yellow/green to match).
2. **Filter control**: `route_id`.
3. A short text box explaining the map is a *reconstruction* from GPS
   traces, not a live vehicle tracker — see `docs/geospatial.md` for
   methodology if anyone asks.

### Page 5 — Data Trust (optional but a nice differentiator)

*Question: "Can I trust everything I just looked at?"*

Most stakeholder dashboards never show this — including it is a
deliberate signal that the numbers behind pages 1-4 are backed by an
actual monitoring pipeline, not a spreadsheet someone updates by hand.

1. **Scorecard**: `data_freshness_minutes` (latest row).
2. **Scorecard**: `pct_missing_gps` (latest row).
3. **Table**: last 10 snapshots from `TP - Data Quality`, showing the
   trend of `quality_checks_passed` over time.

---

## Step 3: Polish

- **Theme**: Report → Theme and Layout → pick one consistent theme
  across all 5 pages (don't leave it default gray).
- **Report name**: rename from "Untitled Report" to something like
  "TransitPulse — Fleet Performance & Health".
- **Page names**: rename each page tab (double-click the tab) to match
  the section headers above, not "Page 1", "Page 2".
- **Chart titles**: every chart needs a plain-language title a
  non-technical reader understands without opening this guide — "Delay %
  by Route", not "fact_route_performance.delay_pct".

---

## Step 4: Share as a public link

1. Top-right **Share** button → **Manage access**.
2. Change access from "Restricted" to **"Anyone with the link"**, and
   set the role to **Viewer**.
3. Copy the link — this is what goes in your portfolio/resume.
4. Sanity-check it in an incognito window (logged out of Google) to
   confirm it actually loads without requiring sign-in.

---

## Step 5: The actual gate test

This is the one from the project plan, and it's not optional — **show
the dashboard (Page 1 alone is enough) to someone non-technical** and
ask them to explain back to you what it's telling them, with no help
from you.

If they can point at the bar chart and say something like "these two
routes are running slow, and the fleet health page would tell me if
that's the bus's fault or the road's" — you've built it right. If they
can't get past "I don't know what delay_pct means," simplify: bigger
takeaway text boxes, fewer fields per table, clearer chart titles. This
is the actual skill the underlying job is testing for, not the chart
count.
