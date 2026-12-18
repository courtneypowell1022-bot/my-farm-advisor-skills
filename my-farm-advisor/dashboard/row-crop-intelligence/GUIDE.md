---
name: row-crop-intelligence
description: Build and serve a grower-level Row Crop Intelligence Dash dashboard from cached field boundaries, SSURGO soil, NASA POWER weather, CDL rotation history, and Sentinel-2 NDVI for every field a grower manages.
version: 1.0.0
author: Boreal Bytes
tags: [dashboard, dash, plotly, grower, soil, weather, cdl, ndvi, geospatial, sustainability]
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
- **SSURGO soil** — area-weighted field properties and a transparent 0–100 Soil Health Score.
- **NASA POWER weather** — Apr 1 – Oct 31 GDD, precipitation, heat days, wet days and dry spells.
- **USDA CDL crop history** — 2019–2023 crop mix, rotation sequence and crop-diversity indicator.
- **Sentinel-2 NDVI** — real in-season scene statistics where imagery exists, with honest partial coverage.
- **Decision support** — filtered KPIs, generated findings, ranked actions, a field explorer, and method/caveat text.

Raw inputs under `growers/` are read-only. All generated artifacts are written
outside the repository under the runtime data root.

## When to use it

Use this skill when the task is to:

- create or refresh the grower-level row-crop dashboard;
- compare every field a grower manages on soil, climate, rotation and crop health;
- give an agronomist or grower a repeatable interactive screening view;
- locate the built dashboard tables, boundaries and provenance manifest in the runtime.

Do **not** use it as a lab fertility test, yield forecast, variable-rate
prescription, or as a substitute for field scouting. See the caveats below.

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
            │   ├── <state>_weather_<start>_<end>.csv
            │   ├── <state>_<year>_cdl.csv              # one per CDL year
            │   └── <state>_crop_rotation.csv
            └── fields/
                └── <field_slug>/
                    ├── boundary/field_boundary.geojson   # fallback if farm boundary missing
                    └── satellite/sentinel/<year>/<scene>/<scene>_ndvi.tif  # optional
```

Required columns are validated rather than guessed: weather needs `field_id`,
`date`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`; SSURGO summary needs `field_id`,
`avg_om_pct`, `avg_ph`, `avg_cec`, `total_aws_inches`, `drainage_class`; CDL
tables need `field_id`, `crop_name`, `pct`; rotation needs `field_id`,
`rotation_sequence`, `crop_diversity`, `corn_years`, `soybean_years`.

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
├── soil_health.csv         # raw SSURGO values, component scores, weighted points
├── weather_field_year.csv  # one growing season per field-year
├── crop_mix.csv            # per-field, per-CDL-year crop shares and source
├── ndvi_year.csv           # field-year scene count, seasonal mean, peak, peak date
├── ndvi_timeseries.csv     # scene-level clipped NDVI mean, p10, p90
├── boundaries.geojson      # WGS84 field boundaries + dashboard properties
└── manifest.json           # scope, years, parameters, coverage, hashes, caveats
```

The manifest records SHA-256 hashes and relative paths for every input used,
including each NDVI scene file, plus the exact build parameters, key metrics,
output row counts and warnings. Re-running the build is deterministic apart
from `generated_at` timestamps.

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

### Weather and climate

Growing season is **April 1 – October 31**. GDD uses daily mean capped at 30°C
and floored at 10°C, minus a 10°C base, summed over the season. Also computed
per field-year: precipitation total (mm), days with Tmax ≥ 35°C, wet days
(≥ 1 mm), longest dry spell (< 1 mm), average Tmax and Tmin. Only years with a
complete season for every field in the farm scope are kept; the build fails if
no complete year exists.

### Crop diversity and rotation

Annual CDL tables are normalized to 100% corn / soybean / other shares per
field-year. The latest common CDL year supplies the default crop label;
rotation history supplies the sequence, crop diversity, corn/soybean year
counts, a continuous-corn flag and a single-crop flag. The CDL year range and
weather year range can differ (currently 2019–2023 vs. 2021–2025).

### NDVI and honest coverage

Sentinel-2 scenes from Apr 1 – Oct 31 are clipped to each field boundary with
rasterio. For each field-year: scene count, unweighted mean of scene means,
peak scene mean, peak date, and min/max scene mean. Only fields with real cached
scenes appear in NDVI charts; uncovered fields are blank/omitted and never
imputed. In the current runtime only 8 of 30 fields (Iowa and Illinois fields
1–4) have Sentinel-2 coverage, so NDVI is a within-covered-fields indicator,
not a whole-operation ranking.

## Dashboard sections

The Dash app is source in `src/dashboard_app.py` with chart builders in
`src/dashboard_charts.py`, reusable layout pieces in `src/dashboard_components.py`,
and data preparation in `src/dashboard_data.py`.

1. **Overview** — global grower/year filter bar, six KPI cards, dynamic findings and ranked next steps.
2. **Soil & sustainability** — stacked component ranking, organic-matter vs. CEC scatter sized by AWC, score formula and weight card, lowest-field detail, crop mix/rotation chart.
3. **Geospatial map** — shared-scale choropleth panels by grower (Albers USA equal-area view; WGS84 boundaries) with metric selector for Soil Health Score, rotation diversity, precipitation and heat days.
4. **Weather & climate** — annual precipitation / heat-day trend and rainfall vs. GDD bubble snapshot, seasonal insight card and definitions.
5. **Crop health** — peak NDVI field-year heatmap with hover details and explicit partial-coverage narrative.
6. **Field explorer** — sortable/filterable one-row-per-field table with all core metrics.
7. **Methods & provenance** — input coverage, source summary, caveats and re-run commands.

Changing **Grower / operation** filters every section to all fields that grower
manages. Changing **Weather year** updates weather-sensitive KPIs and climate
charts. The map metric is interactive and uses the same filtered scope.

## Reading caveats

- Soil score is screening, not a lab test; survey data can lag management and does not show within-field variability.
- NASA POWER is gridded at field centroids; fields on one farm have nearly identical weather, so field-to-field climate ranking is weak while regional and year-to-year differences are useful.
- CDL is a 30 m classified raster; shares describe pixels, not managed acres or yield.
- Sentinel-2 NDVI coverage is partial; seasons have uneven scene counts and cloud/revisit gaps. Peak and seasonal mean are indicators for scouting, not yield forecasts.
- A low soil score or continuous-corn flag is a prompt to investigate, not an automatic prescription.

## Local validation

```bash
"$PY" "$SKILL" --grower all --check-inputs
"$PY" "$SKILL" --grower all --build
bash scripts/validate.sh
scripts/check-commit-scope.sh --range mine/main..HEAD
```

`--check-inputs` fails loudly if a grower, farm, boundary, weather year, CDL
year, required column or field-level soil summary is missing. The repository
guard rejects runtime directories and generated tables in commits; keep all
dashboard outputs under `DATA_PIPELINE_DATA_ROOT`.

## Extending the skill

- Add a chart in `dashboard_charts.py` and expose it in `dashboard_app.py`.
- Add a metric to `MAP_METRICS` to make it available in the map selector without new callbacks.
- Add a new runtime layer in `dashboard_data.py`, validate its columns, include its inputs in the manifest, and document the coverage/caveats here.
- Reuse the data builder without Dash by importing `dashboard_data.build_dashboard`.

See [`AGENTS.md`](AGENTS.md) for local operating rules and
[`../../../reports/final-project/SUPPLEMENTARY_DASHBOARD_INFO.md`](../../../reports/final-project/SUPPLEMENTARY_DASHBOARD_INFO.md)
for the project narrative, dataset description, interpretation and AI usage notes.
