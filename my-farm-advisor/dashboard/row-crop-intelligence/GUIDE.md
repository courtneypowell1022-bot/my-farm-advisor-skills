---
name: row-crop-intelligence
description: Build and serve a grower-level Row Crop Intelligence Dash dashboard from cached field boundaries, SSURGO soil, NASA POWER weather, CDL rotation history, and Sentinel-2 NDVI for every field a grower manages, including mixed-field sampling scores, spray-window counts and printable grower check-ins.
version: 1.1.0
author: Boreal Bytes
tags: [dashboard, dash, plotly, grower, soil, weather, cdl, ndvi, geospatial, sustainability, sampling, spray-window, check-in]
---

# Workflow: row-crop-intelligence

## Description

This workflow is the reusable grower-level dashboard skill created for the Row
Crop Intelligence final project. It reads the approved data-pipeline runtime,
computes analysis-ready field tables and a boundary GeoJSON, and serves an
interactive Dash + Plotly application. One scope selection covers **all fields
on all farms for a grower**, or several/all growers in the runtime.

The dashboard combines:

- **Field boundaries** — WGS84 boundaries with centroid, acreage and county context.
- **SSURGO soil** — area-weighted field properties, a transparent 0–100 Soil Health Score, and per-field map-unit component spreads for sampling design.
- **NASA POWER weather** — Apr 1 – Oct 31 GDD, precipitation, heat days, wet days, dry spells and farm-level weather-suitable spray days.
- **USDA CDL crop history** — 2019–2023 crop mix, rotation sequence and crop-diversity indicator.
- **Sentinel-2 NDVI** — real in-season scene statistics where imagery exists, with honest partial coverage and within-field NDVI spread for the mixed-field sampling score.
- **Decision support** — filtered KPIs, generated findings, ranked actions, a sampling plan and map, a spray-window screen, in-app grower check-ins, printable one-page HTML check-ins, a field explorer, and method/caveat text.

Raw inputs under `growers/` are read-only. All generated artifacts are written
outside the repository under the runtime data root.

## When to use it

Use this skill when the task is to:

- create or refresh the grower-level row-crop dashboard;
- compare every field a grower manages on soil, climate, rotation and crop health;
- decide which fields justify zone sampling vs. one simple composite sample;
- count monthly weather-suitable spray days and compare them with watchlist fields;
- produce one-page grower check-ins in the app and as standalone printable HTML;
- locate the built dashboard tables, boundaries and provenance manifest in the runtime.

Do **not** use it as a lab fertility test, yield forecast, variable-rate
prescription, spray product-label decision, field-trafficability test, or as a
substitute for field scouting. See the caveats below.

## Runtime inputs

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/
└── <grower_slug>/
    ├── grower.json
    └── farms/
        └── <farm_slug>/
            ├── farm.json
            ├── boundary/field_boundaries.geojson
            ├── derived/tables/
            │   ├── <state>_ssurgo_summary.csv
            │   ├── <state>_full_ssurgo.csv            # component rows for soil mix
            │   ├── <state>_weather_<start>_<end>.csv
            │   ├── <state>_<year>_cdl.csv              # one per CDL year
            │   └── <state>_crop_rotation.csv
            └── fields/
                └── <field_slug>/
                    ├── boundary/field_boundary.geojson   # fallback if farm boundary missing
                    ├── soil/ssurgo_soil_types.geojson    # per-field map-unit polygons
                    └── satellite/sentinel/<year>/<scene>/<scene>_ndvi.tif  # optional
```

Required columns are validated rather than guessed:

- weather needs `field_id`, `date`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, `T2M`, `RH2M`, `WS10M`;
- SSURGO summary needs `field_id`, `avg_om_pct`, `avg_ph`, `avg_cec`, `total_aws_inches`, `drainage_class`;
- full SSURGO needs `field_id`, `mukey`, `compname`, `comppct_r`, `drainagecl`, `hzdept_r`, `hzdepb_r`, `om_r`, `awc_r`, `claytotal_r`;
- each selected field needs `soil/ssurgo_soil_types.geojson` with a `mukey` column and positive-area features;
- CDL tables need `field_id`, `crop_name`, `pct`; rotation needs `field_id`, `rotation_sequence`, `crop_diversity`, `corn_years`, `soybean_years`.

`mukey` is joined as text (trailing `.0` removed) between the per-field GeoJSON
and the farm full SSURGO component table.

## Quick start

Use the data-pipeline virtualenv, which already includes Dash, Plotly,
geopandas, rasterio, pandas and numpy (or install `requirements.txt`):

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
SKILL=my-farm-advisor/dashboard/row-crop-intelligence/src/row_crop_dashboard.py

# 1. Validate the runtime contract (fast; no outputs written)
"$PY" "$SKILL" --grower all --check-inputs
"$PY" "$SKILL" --grower ia-grower-01 --check-inputs

# 2. Build analysis-ready runtime artifacts for all growers / one grower
"$PY" "$SKILL" --grower all --build
"$PY" "$SKILL" --grower ia-grower-01 --build

# 3. Serve the Dash app from the built artifacts
"$PY" "$SKILL" --grower all --serve --host 127.0.0.1 --port 8050
# or build and serve in one command
"$PY" "$SKILL" --grower all --build --serve --port 8050

# 4. Export a self-contained static HTML dashboard (plus printable check-ins)
"$PY" "$SKILL" --grower all --export-html
```

Open <http://127.0.0.1:8050>. `--grower` is repeatable and accepts
comma-separated slugs (`--grower ia-grower-01,il-grower-01`). `--data-root`
overrides `DATA_PIPELINE_DATA_ROOT`.

The `--serve` command expects existing artifacts for that scope; use `--build`
first or pass both flags. This is a local development server intended for a
trusted analyst workstation, not an authenticated public deployment.

## Runtime outputs

Default scope directory (single grower uses the grower slug, multiple/all
growers use `all-growers`):

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/derived/dashboards/
row-crop-intelligence/<scope-slug>/latest/
├── field_summary.csv       # one row per field, joined analysis-ready summary
├── field_sampling.csv      # soil/crop-health mix, mixed score, design, priority, flags
├── soil_health.csv         # raw SSURGO values, component scores, weighted points
├── spray_days_monthly.csv  # farm-year-month suitable spray days and share
├── weather_field_year.csv  # one growing season per field-year
├── crop_mix.csv            # per-field, per-CDL-year crop shares and source
├── ndvi_year.csv           # field-year scene count, seasonal mean, peak, peak date
├── ndvi_timeseries.csv     # scene-level clipped NDVI mean, p10, p90
├── boundaries.geojson      # WGS84 field boundaries + dashboard properties
├── checkins/
│   └── <grower>_checkin.html  # standalone printable one-page check-in per grower
├── static/                  # written by --export-html (optional)
│   ├── index.html           # self-contained interactive dashboard (works offline)
│   ├── row-crop-intelligence-dashboard.html  # same file under a descriptive name
│   └── checkins/            # printable check-ins copied alongside for links
└── manifest.json           # scope, years, parameters, coverage, hashes, caveats
```

`field_sampling.csv` has one row per selected field and `spray_days_monthly.csv` has one row per grower, farm,
weather year and Apr–Oct month. The manifest records SHA-256 hashes and
relative paths for every input used — including per-field soil-type GeoJSON,
full SSURGO tables and each NDVI scene file — plus exact build parameters,
coverage counts, key metrics, output row counts and warnings. Re-running the
build is deterministic apart from `generated_at` timestamps.

## What is computed

### Soil Health Score (0–100 screening index)

A fixed-band weighted index from field-area-weighted SSURGO components. Fixed
bands mean adding a field does not change another field's score.

| Component | Weight | Scoring band |
| --- | ---: | --- |
| Organic matter | 30% | linear 1–8% |
| pH | 20% | 100 inside 6.0–7.0; linear to 0 at pH 4.5 or 8.5 |
| CEC | 20% | linear 5–35 meq/100 g |
| Available water capacity | 15% | linear 1.5–10 in |
| Drainage | 15% | well 100; moderately well 85; somewhat poor 65; poor 40; very poor 20 |

Each field also records its lowest-scoring component as `soil_constraint`.
The score is a **screening indicator** to prioritize sampling and investigation,
not a lab result, yield prediction or regulatory metric.

### Mixed-field sampling score (0–100, design only)

The mixed-field score recommends **sampling design** (how many samples to take),
not sampling urgency. All bands are fixed absolute bands, never per-grower
quantiles, so adding a field does not change an existing field's score.

```text
mixed_field_score = 0.60 × soil_mix_score + 0.40 × crop_health_mix_score   (NDVI exists)
mixed_field_score = soil_mix_score                                         (no NDVI — partial)
```

**Soil mix (60% of mixed score where NDVI exists; all of it on partial fields)**

```text
soil_mix_score = 0.60 × property_contrast + 0.40 × soil_type_diversity
property_contrast = mean(OM spread score, AWC spread score, clay spread score, drainage spread score)
```

The four property spreads are weighted `p90 − p10` across SSURGO components in
each field, each scaled linearly to 0–100 with fixed bands:

| Property | Fixed band | Component value |
| --- | ---: | --- |
| Organic matter spread | 0–4 percentage points | shallowest horizon `om_r` |
| AWC spread | 0–0.06 in/in | thickness-weighted mean of `awc_r` across horizons |
| Clay spread | 0–20 percentage points | shallowest horizon `claytotal_r` |
| Drainage class spread | 0–2.5 classes | drainage class mapped 0–4 (well → very poor) |

Component weight = per-field map-unit area share in equal-area projection
(`EPSG:5070`) from `fields/<field>/soil/ssurgo_soil_types.geojson` × normalized
`comppct_r` from the farm full SSURGO table. Component rows are deduplicated by
`field_id, mukey, compname` before weighting. Weighted quantiles keep extreme
outliers (for example a 65% organic-matter component) from dominating a range.

`soil_type_diversity` uses **inverse Simpson effective map units**
`1 / Σp²` from the same equal-area map-unit area shares, scaled linearly from
1 to 10 effective units → 0–100. This rewards even mixtures of soil types and
avoids raw map-unit count as the driver.

**Crop-health mix (40% of mixed score where NDVI exists)**

For each covered field, compute scene-level within-field NDVI spread
`p90_ndvi − p10_ndvi` from real Sentinel-2 scenes, take the median across all
scenes/seasons, and scale it linearly from 0 to 0.18 NDVI units → 0–100.
Fields with no real Sentinel-2 NDVI have no crop-health mix and are scored
soil-only; NDVI is never synthesized or imputed.

**Partial status and label**

`sampling_partial = true` when NDVI is unavailable. Those fields use
`mixed_field_score = soil_mix_score` and are labelled
**“Partial — soil only; NDVI unavailable.”** in the map, charts, tables,
manifest, check-ins and printable HTML. Missing NDVI is never treated as
healthy, low, or zero.

**Sampling design split vs. urgency**

| Mixed-field score | Sampling design | Zones |
| ---: | --- | ---: |
| ≥ 80 | Zone sampling | 3 zones |
| 60–79 | Zone sampling | 2 zones |
| < 60 | Simple composite sample | 1 sample |

The fixed absolute threshold is **≥ 60 → zone sampling (2–3 zones)**, **< 60 →
one simple composite sample**, recorded as `split_threshold: 60` in the manifest.
Sampling design is kept separate from sampling urgency. `sampling_priority`
(High/Medium/Routine) comes from check-in soil-constraint flags: 2+ soil flags →
High, 1 soil flag → Medium, otherwise Routine. Low crop health does not set
priority because NDVI coverage is partial.

### Weather, climate and spray-window screen

Growing season is **April 1 – October 31**. GDD uses daily mean capped at 30°C
and floored at 10°C, minus a 10°C base, summed over the season. Also computed
per field-year: precipitation total (mm), days with Tmax ≥ 35°C, wet days
(≥ 1 mm), longest dry spell (< 1 mm), average Tmax and Tmin. Only years with a
complete season for every field in the farm scope are kept; the build fails if
no complete year exists.

For the **spray-window screen**, average each farm's daily `T2M`,
`PRECTOTCORR`, `RH2M` and `WS10M` across its fields on each date, then apply the
fixed thresholds to that farm-day:

- wind `WS10M ≤ 4.5 m/s`
- precipitation `PRECTOTCORR ≤ 0.2 mm`
- mean temperature `5–30°C`
- relative humidity `RH2M ≤ 90%`

Count suitable days by grower/farm, year and Apr–Oct month (all seven months
retained even when zero), with `total_days`, `spray_days`, `suitable_share_pct`
and `fields_in_farm`. Missing daily variables count as unsuitable. NASA POWER
is gridded at field centroids, so these are **farm/operation-level screening
counts**, not field-level spray records, product-label windows or
field-trafficability tests. Comparing counts with stressed/watchlist fields is
screening, not causal.

### Crop diversity and rotation

Annual CDL tables are normalized to 100% corn / soybean / other shares per
field-year. The latest common CDL year supplies the default crop label;
rotation history supplies the sequence, crop diversity, corn/soybean year
counts, a continuous-corn flag and a single-crop flag. The CDL year range and
weather year range can differ (currently 2019–2023 vs. 2021–2025).

### NDVI and honest coverage

Sentinel-2 scenes from Apr 1 – Oct 31 are clipped to each field boundary with
rasterio. For each field-year: scene count, unweighted mean of scene means,
peak scene mean, peak date, min/max scene mean, p10/p90 and median scene spread
(`p90 − p10`) for the sampling score. Only fields with real cached scenes appear
in NDVI charts; uncovered fields are blank/omitted and never imputed. In the
current runtime only 8 of 30 fields (Iowa and Illinois fields 1–4) have
Sentinel-2 coverage, so NDVI is a within-covered-fields indicator, not a
whole-operation ranking.

### Grower check-in flags and printable HTML

Fixed check-in thresholds (recorded in `manifest.parameters.checkin`):

| Flag | Rule | Notes |
| --- | --- | --- |
| Low crop health | five-year mean peak NDVI < 0.65 | only evaluated when NDVI exists |
| Poor drainage | drainage class is **poorly** or **very poorly drained** | somewhat poorly drained is not flagged |
| Low organic matter | field-average OM < 3.0% |  |
| Low Soil Health Score | Soil Health Score < 55 | optional context flag |

Missing NDVI is displayed as unavailable, never as low crop health or healthy.
The sample runtime flags IA 9 fields (poor drainage), IL 7 fields (2 low OM,
6 low Soil Health Score, 2 low NDVI) and NE 10 fields (10 low OM, 7 low Soil
Health Score). Each grower gets an in-app one-page view that follows the shared
grower/year filters and a standalone printable HTML file
`checkins/<grower>_checkin.html` rendered at build time (all-year baseline;
the app also serves it at `/printable-checkin/<grower>`).

## Static HTML export

The Dash app needs a Python server, which GitHub Pages cannot run. For
sharing, submission or static hosting, `--export-html` renders the same
dashboard into `static/index.html`:

- one self-contained file with embedded Plotly charts, CSS and data — opens
  directly in a browser with no server or internet connection;
- client-side grower/year filters, map metric selector, hover details and
  sortable/searchable sampling and field tables all work;
- printable per-grower check-ins are also copied to `static/checkins/`; the
  print links work in the hosted folder and, because the check-in HTML is
  embedded in the dashboard, also open from the single HTML file when shared alone;
- generated HTML stays under `${DATA_PIPELINE_DATA_ROOT}` and is never
  committed to the skill repository.

## Dashboard sections

The Dash app is source in `src/dashboard_app.py` with chart builders in
`src/dashboard_charts.py`, reusable layout pieces in `src/dashboard_components.py`,
check-in payload/HTML rendering in `src/dashboard_checkin.py`, and data
preparation in `src/dashboard_data.py`.

1. **Overview** — global grower/year filter bar, six KPI cards, dynamic findings, ranked next steps and data-derived interpretation & context (north/south geography, climate/coverage and drainage–vegetation readings with causal caveats).
2. **Soil & sustainability** — stacked component ranking, organic-matter vs. CEC scatter sized by AWC, score formula and weight card, lowest-field detail, crop mix/rotation chart.
3. **Sampling plan** — mixed-field score stacked bars (soil-mix and crop-health contributions, striped amber partial soil-only bars, fixed 60/80 lines), formula/component cards, insight stats and a sortable/filterable sampling audit table.
4. **Geospatial map** — shared-scale choropleth panels by grower on an Albers USA equal-area view (WGS84 boundaries); defaults to mixed-field sampling score with zone/simple centroid markers, sampling-design legend entries and hover showing sampling design, partial status, priority and context. Metric selector also offers Soil Health Score, rotation diversity, precipitation and heat days.
5. **Weather & climate** — annual precipitation / heat-day trend and rainfall vs. GDD bubble snapshot, seasonal insight card and definitions.
6. **Spray window** — monthly weather-suitable spray days by grower (selected year or five-year mean) stacked above watchlist/stress flags per grower, with thresholds, insight and screening-not-causal text.
7. **Crop health** — peak NDVI field-year heatmap with hover details and explicit partial-coverage narrative.
8. **Grower check-in** — in-app one-page check-in per grower with watchlist flags/evidence, sampling design and priority, next checks, spray context and standalone printable HTML path/link.
9. **Field explorer** — sortable/filterable one-row-per-field table with all core metrics.
10. **Methods & provenance** — input coverage, source summary, caveats and re-run commands.

Changing **Grower / operation** filters every section to all fields that grower
manages. Changing **Weather year** updates weather-sensitive KPIs, climate
charts, spray-day counts and in-app check-in spray context. Soil, rotation,
sampling score and NDVI use all available history in the selected scope. The
map metric is interactive and uses the same filtered scope.

## Reading caveats

- Soil score is screening, not a lab test; survey data can lag management and does not show within-field variability.
- Mixed-field sampling score is a design screen: partial soil-only fields are not directly comparable to full scores without noting the NDVI gap; missing NDVI is unavailable, not healthy or low.
- Soil-type diversity is based on equal-area map-unit shares, not raw map-unit counts; component spreads rely on survey component data and should be confirmed with field sampling.
- NASA POWER is gridded at field centroids; fields on one farm have nearly identical weather, so field-to-field climate ranking is weak while regional and year-to-year differences are useful. Spray-day counts are farm-level screening totals, not field trafficability or product-label windows; comparison with stressed fields is not causal.
- CDL is a 30 m classified raster; shares describe pixels, not managed acres or yield.
- Sentinel-2 NDVI coverage is partial; seasons have uneven scene counts and cloud/revisit gaps. Peak and seasonal mean are indicators for scouting, not yield forecasts.
- A low soil score, watchlist flag or continuous-corn flag is a prompt to investigate, not an automatic prescription.

## Local validation

```bash
"$PY" "$SKILL" --grower all --check-inputs
"$PY" "$SKILL" --grower all --build
"$PY" "$SKILL" --grower ia-grower-01 --check-inputs
"$PY" "$SKILL" --grower ia-grower-01 --build
bash scripts/validate.sh
scripts/check-commit-scope.sh --range mine/assignment-3..HEAD
```

Use the base branch your feature branch was cut from in place of `mine/assignment-3`
(for this repository's `final-project` branch the final-project-only diff is
`mine/assignment-3..HEAD`). `--check-inputs` fails loudly if a grower, farm, boundary, weather year, CDL
year, required column, field-level soil summary, per-field soil-type GeoJSON or
full SSURGO component table is missing. The repository guard rejects runtime
directories and generated tables in commits; keep all dashboard outputs under
`DATA_PIPELINE_DATA_ROOT`.

## Extending the skill

- Add a chart in `dashboard_charts.py` and expose it in `dashboard_app.py`.
- Add a metric to `MAP_METRICS` to make it available in the map selector without new callbacks.
- Add a new runtime layer in `dashboard_data.py`, validate its columns, include its inputs in the manifest, and document the coverage/caveats here.
- Keep fixed thresholds/weights in `dashboard_data.py`, mirror them in the manifest, and reuse them from chart/check-in code.
- Reuse the data builder without Dash by importing `dashboard_data.build_dashboard`, and reuse check-in payloads/HTML via `dashboard_checkin.py`.

See [`AGENTS.md`](AGENTS.md) for local operating rules and
[`../../../reports/final-project/SUPPLEMENTARY_DASHBOARD_INFO.md`](../../../reports/final-project/SUPPLEMENTARY_DASHBOARD_INFO.md)
for the project narrative, dataset description, interpretation and AI usage notes.
