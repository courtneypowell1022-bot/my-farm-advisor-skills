---
name: field-season-storyline
description: Build one aligned four-panel dashboard per field-year - Sentinel NDVI, daily and cumulative precipitation, temperature extremes, and cumulative GDD - with numbered event markers and short generated captions.
version: 1.0.0
author: Boreal Bytes
tags: [eda, ndvi, sentinel, weather, gdd, precipitation, dashboard, time-series]
---

# Workflow: field-season-storyline

## Description

This workflow turns one field and one growing season into a single reviewable
figure. It reads the approved `data-pipeline` runtime and writes:

- `dashboard.png` — four stacked panels on one shared Apr 1 – Oct 31 axis.
- `metrics.json` — the numbers behind the figure, plus captions and markers.
- `events.csv` — every detected event, including events not drawn.
- `cdl_<field>_<year>.csv` — only when the crop came from the CDL raster.

The panels are fixed and in this order:

| Panel | Content | Encoding |
|---|---|---|
| 01 | NDVI | Sentinel-2 field mean, p10–p90 band, canopy-closure reference |
| 02 | Precipitation | daily bars, cumulative line on a right axis, heavy-rain and dry-spell shading |
| 03 | Temperature and extremes | Tmax/Tmin lines, daily range fill, 35 °C and 0 °C references, heat and frost shading |
| 04 | Cumulative GDD | base 10 °C, cap 30 °C, scene dates, 50 % marker |

Numbered markers are placed at up to six dates and run as dashed lines through
all four panels, so a rainfall or heat event can be read against the NDVI curve
on the same day. Five or fewer generated captions sit under the figure.

## When to use it

Use it when a single field has a multi-year Sentinel-2 record and daily weather,
and the question is some version of:

- What happened in this field this season, in order?
- Did NDVI green-up, peak, and senesce early or late compared with another year?
- Did a heat spell, dry spell, or heavy rain line up with a change in the canopy?
- How much of the seasonal heat had accumulated by the time the canopy peaked?

Do not use it for yield estimation, soil analysis, cross-field ranking, or
interactive dashboards. It draws one field-year per image and does not compare
fields directly.

## Runtime inputs

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/
├── growers/<grower>/farms/<farm>/
│   ├── derived/tables/<state>_<year>_cdl.csv        # CDL years the pipeline has
│   └── fields/<field_id>/
│       ├── boundary/field_boundary.geojson           # OGC:CRS84
│       ├── weather/daily_weather.csv                 # T2M, T2M_MAX, T2M_MIN, PRECTOTCORR
│       └── satellite/
│           ├── sentinel/<year>/<scene>/sentinel_<date>_ndvi.tif
│           │                            sentinel_<date>_scl.tif
│           └── landsat/<year>/<scene>/..._ndvi.tif, ..._qa_pixel.tif
└── shared/cdl/rasters/CDL_<year>_<fips>.tif          # fallback for years past the tables
```

The workflow never writes inside `growers/` or `shared/`.

## Quick start

Use the pipeline virtualenv so `rasterio`, `pyproj`, `numpy`, `matplotlib`, and
`Pillow` resolve:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
PY="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python"
SKILL=my-farm-advisor/eda/field-season-storyline/src/field_season_storyline.py

# Validate the input contract first (fast, no plotting)
"${PY}" "${SKILL}" --field ia-r3 --year 2023 --check-inputs

# One year, then every year that has satellite data
"${PY}" "${SKILL}" --field ia-r3 --year 2023
"${PY}" "${SKILL}" --field ia-r3 --all-years
```

Default output:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/derived/eda/field-season-storyline/<field_id>/<year>/
```

`--all-years` walks the sensor year directories, so a field with 2021–2025
Sentinel data gets five dashboards from one command. Year discovery tests for
directories, so a `manifest.json` beside the year folders is ignored.

### Options that change the analysis

| Flag | Default | Effect |
|---|---|---|
| `--sensor` | `sentinel` | `landsat` swaps the scene source and the 10 m/30 m resolution note |
| `--season-start`, `--season-end` | `04-01`, `10-31` | season window in `MM-DD` |
| `--gdd-base`, `--gdd-cap` | `10`, `30` | GDD base and daily maximum cap, °C |
| `--heavy-rain-mm` | `25` | heavy-rain threshold |
| `--hot-c` | `35` | hot-day threshold for spells |
| `--cool-c` | `22` | cool-period threshold for June–August |
| `--dry-spell-days` | `10` | minimum run of days below 1 mm |
| `--out` | `derived/eda/field-season-storyline` | output root |
| `--root` | `$DATA_PIPELINE_DATA_ROOT` | runtime root |
| `--clean` | off | clear this field's output before building |

`--check-inputs` reports and exits without writing. It fails when the boundary,
weather, or scenes are missing, when fewer than four usable scenes remain, or
when more than 5 % of season weather days are absent.

## What is computed

- **NDVI** per scene: field mean, p10 and p90 across valid pixels, valid-pixel
  share, and cloud/shadow/snow share from the SCL band.
- **Greening** as the steepest positive NDVI interval, not a fixed threshold.
  In 2023 the series sits near 0.20 on 20 Jun, and in 2021 near 0.21 on 26 May,
  so a "first scene above 0.30" rule would mislabel bare soil.
- **Peak** as the highest scene mean, with the percentage of seasonal GDD
  accumulated by that date.
- **Senescence** as the first sustained decline after the peak, starting at the
  peak scene when the drop begins there.
- **Plateau** as two or more flat intervals above 0.40, and a **dip** when an
  interior scene sits below both neighbours.
- **Weather**: season precipitation total, heavy-rain days, dry spells (runs of
  at least 10 days below 1 mm, severe at 14), hot days (≥ 35 °C), warm days
  (≥ 30 °C), cool periods (≥ 3 June–August days with Tmax < 22 °C), frost days
  (Tmin ≤ 0 °C), and the coolest 3-day mean maximum.
- **GDD**: `max(0, (min(Tmax, cap) + max(Tmin, base)) / 2 − base)` per day,
  summed from Apr 1, floored at zero, with the date half the seasonal total is
  reached.
- **Crop**: the dominant CDL class for the field-year from the derived table,
  falling back to the shared CDL raster when the tables stop earlier.

Events are all written to `events.csv`. The figure numbers at most six dates,
chosen by priority with a four-day minimum separation, so markers never stack.

## Artifacts and the story each tells

| Artifact | Question | Story |
|---|---|---|
| `dashboard.png` | What happened this season, and in what order? | Four aligned panels with shared markers; visual changes trace to numbered events. |
| `metrics.json` | What are the exact numbers? | Scene table, season totals, event counts, captions, markers, and input warnings. |
| `events.csv` | Which events were detected but not drawn? | Full event list with date, end date, value, panel, severity, and length. |
| `cdl_<field>_<year>.csv` | Where did the crop label come from? | Dominant class, share, and source raster for raster-derived years. |

`dashboard.png` is written through a size ladder: 110 dpi at 256 colours first,
dropping to 192 colours and then 100 dpi until the file fits under 100 KB. A
season normally lands at 94–97 KB at 1430 × 1705 px. The figure is
deterministic; rerunning the same inputs produces a byte-identical PNG.

## Reading caveats

- **Seven usable scenes per season is typical.** Gaps of 28–47 days mean
  green-up is bracketed, not dated. A caption says so when the gap is long.
- **Weather is gridded NASA POWER.** Fields on one farm share nearly identical
  values, so cross-field weather differences are small and this workflow does
  not test them.
- **SCL quality is reported, not repaired.** The band shows cloud, shadow, and
  snow share; scenes here are clean, but a contaminated scene is still plotted
  with a warning.
- **CDL years can lag the satellite years.** The runtime tables stop at 2023
  while scenes run to 2025, so later years read `shared/cdl/rasters/`. The
  figure title marks those years `[CDL raster]` and a small CSV records the
  derivation.
- **A dry spell is a rainfall gap, not a soil-moisture measurement.** The
  threshold is days below 1 mm, which can flag a genuinely dry late season even
  when the crop has already senesced.
- **Captions describe, they do not diagnose.** They report what changed, when,
  and in which panel. They do not attribute a change to a cause.

## Output boundary

This workflow writes only under `--out` and never modifies `growers/` or
`shared/`. It does not generate report prose, HTML, or interactive maps. The
committed copies under `reports/assignment-3/` are snapshots; regenerate from
the runtime rather than editing them by hand.

## Validation

```bash
"${PY}" "${SKILL}" --field ia-r3 --year 2023 --check-inputs
bash scripts/validate.sh
```

`--check-inputs` prints the resolved field, crop source, scene inventory,
weather coverage, and any warnings before anything is drawn. It exits non-zero
on a missing input or a season that cannot support four panels.
