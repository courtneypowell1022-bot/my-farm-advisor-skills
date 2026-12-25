# Row Crop Intelligence Dashboard — Supplementary Dashboard Information

**Project:** Final Project, Row Crop Intelligence Data Dashboard  
**Deliverable:** Reusable grower-level dashboard skill, runnable Dash application, updated README, and this supplementary document  
**Skill location:** [`my-farm-advisor/dashboard/row-crop-intelligence/`](../../my-farm-advisor/dashboard/row-crop-intelligence/GUIDE.md)

---

## 1. Project overview

### Purpose

This project turns the field boundaries, soil surveys, weather, crop history and
vegetation layers from the earlier assignments into one repeatable decision-support
product for a row-crop operation. The dashboard is designed for a grower, farm manager,
agronomist or agri-data analyst who needs to answer four practical questions:

1. **Where are the fields, and which ones stand out?** A shared-scale field map shows
   soil and climate metrics across every field the selected grower manages.
2. **Which fields have the strongest or weakest soil screening results, and why?** A
   transparent Soil Health Score breaks each total into its organic-matter, pH, CEC,
   water-capacity and drainage contributions.
3. **How variable are seasonal water and heat, and what does that imply for management?**
   NASA POWER summaries show growing-season rainfall, growing degree days and heat-stress
   days by grower and year.
4. **Where does crop diversity or available crop-health imagery change the priority?**
   CDL rotation history and real Sentinel-2 NDVI scenes are shown with explicit
   coverage limits rather than being extrapolated.

The analytical narrative is **integrated field intelligence**: soil and rotation establish
longer-term risk and opportunity; climate puts each season in context; NDVI provides a
scouting signal where real imagery exists; the map and explorer let the user move from
operation-level pattern to a single field.

### What makes it reusable

The dashboard is not a one-off notebook. It is a skill under
`my-farm-advisor/dashboard/row-crop-intelligence/` with:

- a **grower-aware CLI** (`src/row_crop_dashboard.py`) that validates runtime layers, builds
  analysis-ready tables for one grower or all growers, and serves the Dash app;
- a **data builder** (`src/dashboard_data.py`) that reads the approved data-pipeline runtime,
  derives metrics, records input path/SHA-256 provenance in a manifest, and never modifies
  `growers/`;
- a **Dash + Plotly application** (`src/dashboard_app.py`, `src/dashboard_charts.py`,
  `src/dashboard_components.py`, plus `src/dashboard_checkin.py` for shared check-in
  payloads and printable HTML) with one grower and year filter propagating through all
  sections, including sampling design, spray-window comparison and grower check-ins;
- **docs and dependency information** in `GUIDE.md` and `requirements.txt`.

A single `--grower <slug>` run automatically includes every field on every farm for that
grower. `--grower all` builds the three-grower demonstration view. Raw and generated data
remain in the runtime data root outside Git, satisfying the repository asset limits.

---

## 2. Dataset description

The demo build covers **3 growers, 3 farms and 30 fields** totalling **17,910.4 acres**:
Iowa Grower 01 (10 fields, 6,420.4 ac), Illinois Grower 01 (10 fields, 6,468.9 ac) and
Nebraska Grower 01 (10 fields, 5,021.1 ac). Each grower has one farm in the current runtime,
with two counties represented per grower. Field sizes range from 456.6 to 956.9 acres.

| Layer | Source / format | Coverage in this build | Derived metrics |
| --- | --- | --- | --- |
| Field boundaries | Cached field GeoJSON in WGS84 (EPSG:4326); farm-level layer with per-field fallback | 30/30 fields | Field acreage, centroid longitude/latitude, county/state, boundary crop check |
| Soil | NRCS SSURGO field-area-weighted summary (`*_ssurgo_summary.csv`), full component table (`*_full_ssurgo.csv`) and per-field map-unit polygons (`soil/ssurgo_soil_types.geojson`) | 30/30 fields | Organic matter %, pH, CEC, available water capacity (AWC), clay/sand %, dominant soil, drainage class, erosion risk, component scores and Soil Health Score; map-unit area shares (EPSG:5070), inverse Simpson effective soil types, component-weighted p90−p10 spreads for OM/AWC/clay/drainage and soil-mix contrast/diversity scores |
| Weather | NASA POWER daily meteorology (`*_weather_*.csv`) | 30/30 fields × 2021–2025 = 150 field-years | Apr 1 – Oct 31 precipitation, GDD (base 10°C, cap 30°C), days Tmax ≥ 35°C, wet days (≥ 1 mm), longest dry spell (< 1 mm); farm-day spray suitability from `T2M`, `PRECTOTCORR`, `RH2M`, `WS10M` by grower/farm/year/month |
| Crop history | USDA Cropland Data Layer annual tables (`*_YYYY_cdl.csv`) and `*_crop_rotation.csv` | 30/30 fields × 2019–2023 | Dominant crop, corn/soybean/other pixel shares, rotation sequence, crop diversity, corn/soybean year counts, continuous-corn and single-crop flags |
| Vegetation / NDVI | Cached Sentinel-2 scene `*_ndvi.tif` rasters clipped to field boundaries | 8/30 fields (Iowa 4/10, Illinois 4/10, Nebraska 0/10); 245 in-season scene files; 2021–2025 | Per-scene clipped mean/p10/p90 NDVI, field-year scene count, seasonal mean NDVI, peak scene mean NDVI, peak date, min/max scene mean |
| Field summary | Integrated output tables (`field_summary.csv`, `field_sampling.csv`, `spray_days_monthly.csv`) | 30 fields; 30 sampling rows; 105 spray-month rows | Join of location, soil, rotation, multi-year weather, available NDVI, mixed-field sampling score/design/priority, check-in flags and monthly spray-day counts; plus one printable HTML check-in per grower |

### Data preparation choices

- **Season window:** April 1 – October 31. Weather years are kept only when the growing
  season is complete for every field in the farm scope; the current build retains all five
  years (2021–2025). CDL and weather year ranges are intentionally reported separately
  because they differ (2019–2023 vs. 2021–2025).
- **Soil aggregation:** SSURGO components are already field-area weighted in the derived
  runtime summary. The dashboard uses those field-level summaries rather than re-sampling
  survey polygons, keeping the build fast and consistent with earlier work. The runtime
  tables were refreshed for Iowa, Illinois and Nebraska so all 30 fields have soil values.
- **Crop shares:** Per-field annual CDL class percentages are normalized to 100% corn,
  soybean and other classes. The rotation table supplies the five-year sequence and
  diversity flag.
- **NDVI clipping:** Each Sentinel-2 NDVI raster is transformed from its source CRS to the
  WGS84 boundary geometry and clipped with a rasterio geometry mask. Scene statistics are
  computed only over finite pixels inside the field boundary. Field-years with no scene
  are left missing; nothing is interpolated.
- **Soil mixing inputs:** per-field `soil/ssurgo_soil_types.geojson` polygons are
  projected to equal-area `EPSG:5070` to get map-unit area shares; the farm
  `*_full_ssurgo.csv` component table is deduplicated by `field_id, mukey, compname` and
  weighted by map-unit share × normalized `comppct_r`. OM/clay come from the shallowest
  horizon, AWC is thickness-weighted across horizons, drainage class is ordinal 0–4, and
  component spreads use weighted `p90 − p10` to limit outlier distortion.
- **Analysis-ready runtime location:**
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/derived/dashboards/row-crop-intelligence/<scope>/latest/`.
  The build writes `field_summary.csv`, `field_sampling.csv`, `soil_health.csv`,
  `spray_days_monthly.csv`, `weather_field_year.csv`, `crop_mix.csv`, `ndvi_year.csv`,
  `ndvi_timeseries.csv`, `boundaries.geojson`, `manifest.json` and printable
  `checkins/<grower>_checkin.html` files. The manifest contains input hashes (including
  per-field soil GeoJSON, full SSURGO and weather), years, formulas/thresholds, coverage
  counts, key metrics, output rows and caveats. `--export-html` additionally writes a
  self-contained static copy (`static/index.html` and
  `static/row-crop-intelligence-dashboard.html`) plus printable check-ins under
  `static/checkins/`; this generated HTML stays in the runtime root, not the repository.

---

## 3. Dashboard explanation

### Technology and launch

The application uses **Python, Dash and Plotly** (plus pandas/numpy for data preparation
and geopandas/rasterio for boundaries and NDVI). It is served from the built runtime
artifacts. Dependencies and the exact commands are in the repository root
[`README.md`](../../README.md#row-crop-intelligence-dashboard-final-project) and the skill
[`GUIDE.md`](../../my-farm-advisor/dashboard/row-crop-intelligence/GUIDE.md).

Typical run:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"
SKILL=my-farm-advisor/dashboard/row-crop-intelligence/src/row_crop_dashboard.py
"$PY" "$SKILL" --grower all --check-inputs
"$PY" "$SKILL" --grower all --build
"$PY" "$SKILL" --grower all --serve --port 8050
# optional static export for offline use or static hosting (for example GitHub Pages)
"$PY" "$SKILL" --grower all --export-html
```

### Layout and user controls

The app has a sticky section navigation bar and a single **filter bar** at the top:

- **Grower / operation** — "All growers in this build" or one grower. Selecting a grower
  includes all fields on all of that grower's farms. For a single-grower build the dropdown
  contains that grower's all-fields scope.
- **Weather year** — five-year average or one growing season (2021–2025). The chosen year
  updates the precipitation and heat KPI cards, findings, climate trend marker, bubble
  snapshot and climate interpretation. Soil, rotation and NDVI cards explicitly use all
  available history in the filtered grower scope.

Every section is rendered from the same filtered field set; there are no hard-coded field
IDs or grower names in the charts or insight text.

### Sections and visualization coverage

| Section | What it displays | Requirement addressed |
| --- | --- | --- |
| **Overview** | Six KPI cards: field count, total acreage, mean Soil Health Score, season precipitation, days ≥ 35°C, and peak NDVI average (with covered-field count); scope note; three generated insight lists ("What the data says", "Recommended next steps" and "Interpretation & context" covering geography, climate/coverage and drainage–vegetation readings with explicit non-causal caveats) | KPI / summary, narrative, interpretation and decision support |
| **Soil & sustainability** | (1) Horizontal stacked bar ranking Soil Health Score by weighted component; (2) organic matter vs. CEC scatter with bubble size = AWC and grower color; (3) formula + weight card; (4) lowest-scoring field detail card; (5) stacked corn/soybean/other crop-mix bars by field with rotation hover | Exploratory visualizations (≥ 2), soil health metric with explanation, sustainability / crop diversity |
| **Sampling plan** | Mixed-field score stacked bars (soil-mix contribution + crop-health contribution; striped amber partial soil-only bars; fixed 60 split and 80 three-zone lines); formula and component explanation cards; insight stats; sortable/filterable sampling audit table with design, zones, partial label, priority and watch flags | Sampling score/design storyline, fixed absolute threshold, partial NDVI transparency, design separated from urgency |
| **Geospatial map** | Grower-panel `Choropleth` field map on an Albers USA equal-area view with WGS84 boundaries, field labels and one shared colorbar; defaults to mixed-field sampling score with circle (zone) / square (simple composite) centroid markers and legend entries; dropdown also offers Soil Health Score, rotation diversity, precipitation and heat days; hover includes sampling design, partial status, priority, county, acres, soil, rotation and climate context | Geospatial map colored by mixed-field score with sampling design legend/hover, coordinate/scale treatment, spatial comparison |
| **Weather & climate** | Two-panel annual trend (Apr–Oct precipitation and days ≥ 35°C) with the selected year marked; grower bubble snapshot (precipitation vs. GDD, bubble size = heat days); seasonal insight and definitions cards | Weather / climate visualization connected to management context |
| **Spray window** | Monthly Apr–Oct weather-suitable spray days by grower (selected year or five-year mean) over stacked watchlist/stressed-field flag counts by grower; thresholds, insight and screening-not-causal text | Weather-suitable spray-day counts compared with stressed fields, farm-level screening caveat |
| **Crop health (NDVI)** | Peak NDVI heatmap by field and year for fields with real Sentinel-2 scenes; hover adds seasonal mean, scene count and peak date; coverage explanation and caveat | NDVI / vegetation integration with honest partial coverage |
| **Grower check-in** | In-app one-page card per grower with watchlist flags and evidence, sampling design/priority, next checks, spray-window context and link/path to standalone printable HTML; filters change grower/year scope | One-page grower check-in in-app plus printable HTML per grower |
| **Field explorer** | Sortable and filterable one-row-per-field table with location, acres, latest CDL crop, soil properties, drainage, rotation, 5-year climate and peak NDVI | Integrated field-level metrics, audit trail, explore detail |
| **Methods & provenance** | Coverage summary, source cards, caveat list and copyable re-run commands | Reproducibility, transparency, decision-support context |

### How the Soil Health Score metric was created

The score is a **fixed-band, weighted 0–100 screening index**, not a cohort percentile.
Each component is scored from 0 to 100 using transparent thresholds and then weighted:

```text
Soil Health Score = 0.30 × OM score
                  + 0.20 × pH score
                  + 0.20 × CEC score
                  + 0.15 × AWC score
                  + 0.15 × drainage score
```

- **Organic matter (30%):** linear from 1% (0 points) to 8% (100 points).
- **pH (20%):** 100 points inside 6.0–7.0; linear to 0 at 4.5 and 8.5.
- **CEC (20%):** linear from 5 to 35 meq/100 g.
- **Available water capacity (15%):** linear from 1.5 to 10 inches.
- **Drainage (15%):** well drained 100, moderately well drained 85, somewhat poorly
  drained 65, poorly drained 40, very poorly drained 20.

The field's lowest-scoring component (weighted by score, not raw value) is reported as its
`soil_constraint`. This makes the index interpretable as "where is the biggest drag on
this field's score?" while keeping the formula visible in the app and manifest.

### How the mixed-field sampling score, spray window and check-in work

**Mixed-field sampling score (0–100)** is a sampling **design** screen, not an urgency
ranking. All bands are fixed absolute bands (never per-grower quantiles):

```text
mixed_field_score = 0.60 × soil_mix_score + 0.40 × crop_health_mix_score   (real NDVI exists)
mixed_field_score = soil_mix_score                                         (no NDVI — partial)
soil_mix_score = 0.60 × property_contrast + 0.40 × soil_type_diversity
property_contrast = mean(OM spread score, AWC spread score, clay spread score, drainage spread score)
```

- **Property contrast bands:** weighted `p90 − p10` across components scaled 0–100 with
  fixed bands OM **0–4 pp**, AWC **0–0.06 in/in**, clay **0–20 pp**, drainage **0–2.5
  classes** (drainage mapped well=0, moderately well=1, somewhat poor=2, poor=3, very
  poor=4). Component weight = equal-area map-unit share (EPSG:5070 from
  `ssurgo_soil_types.geojson`) × normalized `comppct_r` from full SSURGO; OM/clay are from
  the shallowest horizon, AWC is the thickness-weighted mean of `awc_r`. Weighted quantiles
  handle extreme component outliers such as a 65% OM row.
- **Soil-type diversity:** inverse Simpson effective map units `1 / Σp²` from equal-area
  map-unit shares, scaled linearly 1–10 effective units to 0–100. This avoids raw map-unit
  count as the driver and rewards even area mixtures.
- **Crop-health mix:** median per-scene within-field `p90_ndvi − p10_ndvi` across all real
  Sentinel-2 scenes/seasons, scaled linearly with fixed band **0–0.18 NDVI units** to 0–100.
- **Partial status:** missing NDVI (22 of 30 fields in the demo) is never synthesized,
  imputed or treated as healthy/low; the field uses soil-only score and is tagged
  **“Partial — soil only; NDVI unavailable.”**
- **Fixed absolute split:** mixed-field score **≥ 60 → zone sampling (2–3 zones)**; **< 60
  → one simple composite sample**. Score ≥ 80 → 3 zones; 60–79 → 2 zones. The threshold is
  recorded in the manifest and uses no per-grower rankings.
- **Design vs. urgency:** `sampling_priority` (High/Medium/Routine) comes from check-in
  soil-constraint flags (2+ soil flags High, 1 Medium, else Routine); low crop health does
  not set priority because NDVI coverage is partial.

**Spray-window screen:** on each date, average `T2M`, `PRECTOTCORR`, `RH2M` and `WS10M`
across the farm's fields, then count a farm-day as suitable when wind **≤ 4.5 m/s**,
precipitation **≤ 0.2 mm**, mean temperature **5–30°C** and RH **≤ 90%**. Count suitable days
by grower/farm, year and Apr–Oct month, retaining all seven months with `total_days`,
`spray_days` and `suitable_share_pct`. Because NASA POWER is gridded at field centroids,
these are farm/operation-level screening counts, not field trafficability or product-label
windows; comparing them with stressed/watchlist fields is screening, not causal.

**Grower check-in flags (fixed thresholds in manifest):** low crop health = covered
five-year mean peak NDVI **< 0.65** (missing NDVI shown as unavailable, not low/healthy);
poor drainage = **poorly or very poorly drained**; low organic matter = field-average OM
**< 3.0%**; optional low Soil Health Score **< 55**. Each grower gets an in-app one-page
view following the filters and a standalone printable HTML file generated at build time in
`checkins/<grower>_checkin.html` (also served by the app at `/printable-checkin/<grower>`).

### How the sustainability indicator works

**Crop diversity** is the count of distinct crops in the 2019–2023 CDL rotation sequence:
1 indicates a single crop in all five years (continuous corn in this runtime) and 2
indicates a corn–soybean rotation. The dashboard shows both the crop-mix chart and the
rotation-diversity map layer. Continuous corn is presented as a **diversification
opportunity**, not an automatic failure; the action text recommends evaluating a soybean
or cover-crop rotation and confirming with the grower's economics and conservation goals.

---

## 4. Analytical interpretation

### 4.1 Soil health: the lowest scores point to water capacity and organic matter

Across the 30-field demo build the mean Soil Health Score is **59.2** (range 45.6–82.4).
Iowa fields average **70.5** (range 57.8–82.4), well above Illinois at **53.4** (45.6–57.2)
and Nebraska at **53.7** (48.5–59.1). The score separates the operations primarily through
organic matter, available water capacity and drainage rather than pH.

- **Highest-scoring fields:** `ia-r1` (82.4), `ia-r2` (81.6) and `ia-r4` (79.9) have high
  organic matter (about 7.9–9.4%) and strong CEC, which more than offset a drainage
  limitation. Their named constraint is drainage—the lowest-scoring component—not a low
  total score. This is an important reading distinction: a constraint identifies where a
  field loses the most points, not necessarily that the field is poor.
- **Lowest-scoring fields:** `il-r3` (45.6, AWC 2.8 in, organic matter 2.6%, continuous
  corn), `ne-r10` (48.5, organic matter 1.9%, somewhat poorly drained, continuous corn) and
  `il-r5` (50.6, AWC 2.8 in). They are the first candidates for targeted soil sampling and
  a water-holding/management review.
- **Component constraints:** AWC is the lowest component on 15 fields, drainage on 8 and
  organic matter on 7. No field is pH-limited in the index; measured pH ranges from 5.90 to
  7.08 and most values sit in the optimal 6.0–7.0 band. That does not mean pH can be
  ignored—it means the current screening index says organic matter, water capacity and
  drainage are the bigger relative gaps in this dataset.
- **Drainage contrast:** 21 fields are somewhat poorly or poorly drained and 9 are well
  drained. The high-scoring Iowa fields show that poor drainage can coexist with high
  organic matter and CEC; the practical question is whether drainage constrains timely
  field access and whether the field should be managed as a wetter, higher-residue system
  rather than assumed to be low potential.

**Action informed by the analysis:** verify the lowest-scoring fields with current soil
tests first, especially `il-r3`, `ne-r10` and `il-r5`. Use the component breakdown to frame
the conversation (water capacity, organic matter or drainage) before changing lime,
nutrient or organic-matter plans.

### 4.2 Crop diversity: continuous corn overlaps some of the lowest soil scores

CDL 2019–2023 shows **25 of 30 fields in a corn–soybean rotation** and **5 fields in
continuous corn**: `il-r3`, `ne-r2`, `ne-r3`, `ne-r6` and `ne-r10`. Four of the five are in
Nebraska and one is in Illinois; no Iowa field is continuous corn. Latest-year CDL labels
split 16 corn and 14 soybean fields, and all 30 boundary crop labels agree with the latest
CDL dominant crop.

The overlap is notable: `il-r3` has both the lowest Soil Health Score and continuous corn,
while `ne-r10` is the second-lowest scorer and continuous corn. The dashboard does not
claim that continuous corn caused the low soil score—the data are observational and the
soil survey and crop years are not a controlled trial. Instead, it flags these fields as
sustainability candidates for a soybean or cover-crop rotation discussion, economics and
conservation-plan review. The other 25 fields retain a rotation-diversity advantage that is
worth protecting as a resilience asset.

### 4.3 Climate: Nebraska carries the clearest heat and water risk

Five-season growing-season means (2021–2025) show three distinct climate settings:

| Grower | GDD (base 10°C, cap 30°C) | Precipitation (mm) | Days ≥ 35°C | Mean longest dry spell (days) |
| --- | ---: | ---: | ---: | ---: |
| Iowa Grower 01 | 1,893.6 | 616.6 | 5.7 | 19.2 |
| Illinois Grower 01 | 2,053.0 | 623.5 | 1.0 | 13.2 |
| Nebraska Grower 01 | 2,205.3 | 480.9 | 20.9 | 17.8 |

- **Nebraska** is both hotter and drier on average: 20.9 heat-stress days and 480.9 mm
  compared with 5.7 days/616.6 mm in Iowa and 1.0 day/623.5 mm in Illinois. The year-to-year
  view sharpens the risk: 2022 averaged 39.1 days ≥ 35°C on 408.1 mm, and 2023 had 24.1
  heat days on 384.2 mm. Even in its wetter 2025 season (615.4 mm), Nebraska still had 9.1
  heat days. Irrigation scheduling, residue cover, hybrid heat tolerance and water-limited
  zones are therefore higher priorities there.
- **Illinois** has low heat exposure (annual mean 1.0 day ≥ 35°C) and the highest average
  rainfall (623.5 mm), but 2021 was notably wet at 812.6 mm. That shifts attention toward
  drainage, field-traffic timing and nutrient placement during wet windows rather than
  heat stress.
- **Iowa** is intermediate in GDD and rainfall with moderate heat exposure; rainfall ranges
  from 477.6 mm in 2022 to 790.2 mm in 2024, showing that seasonal water supply can swing
  substantially within the same operation. Dry-spell timing and stored soil water matter
  even in a humid state.

Weather is gridded NASA POWER at field centroids, so fields on one farm have nearly
identical values. The useful climate comparison is **between growers/regions and between
seasons**, not a ranking of adjacent fields.

### 4.4 Crop health (NDVI): useful within the covered fields, not a 30-field ranking

Only **8 of 30 fields** have real cached Sentinel-2 NDVI scenes: 4 of 10 in Iowa, 4 of 10 in
Illinois and 0 of 10 in Nebraska. Across those 8 fields, 245 in-season scene files cover
2021–2025 (every covered field has scenes in all five years, but with unequal counts by
field-year). The five-year mean peak NDVI across covered fields is about **0.66**, with
field means ranging from **0.640** (`il-r1`) to **0.687** (`ia-r3`).

The heatmap allows a fair within-covered-fields comparison across years: hovering a cell
adds the seasonal mean, scene count and peak date, so the user can see whether a high peak
came from a single scene or a well-sampled season. Seasonal means are lower (roughly
0.35–0.41 across covered fields) because early-season and late-season scenes dilute the
peak; peak NDVI is used as the headline because it is less sensitive to uneven scene counts.
`ia-r3` has the highest covered-field mean peak NDVI, while `il-r3` combines a low soil
score and continuous corn with a mid-range NDVI peak—an example of why no single metric
should drive a decision.

**Coverage caveat:** the app deliberately omits uncovered fields from the NDVI chart and
states the covered-field count in the KPI card, scan text and methods. It does not infer
NDVI for Nebraska or for the six uncovered Iowa/Illinois fields. The appropriate decision
is to use NDVI as a scouting trigger on covered fields and to extend scene ingestion before
using it to prioritize the whole operation. This is also the clearest next data-engineering
task if the dashboard moves into routine use.

### 4.5 Which variables appear most important?

Within the chosen screening framework, **organic matter carries the largest fixed weight
(30%)**, followed by pH and CEC (20% each) and water capacity and drainage (15% each).
Empirically, the fields separate most on **organic matter and available water capacity**
(Iowa high, Illinois low AWC, Nebraska low organic matter and high heat), while **drainage
class** is the most common limiter on the highest-scoring Iowa fields. **Climate exposure**
is more important at the grower/region and season scale than for separating fields within a
farm, and **crop rotation** adds a management-context flag rather than a direct soil-score
input. NDVI is valuable where present but currently too sparse to treat as an
operation-wide driver.

These are screening and decision-support findings, not causal estimates. The runtime has no
yield history, management records, drainage-tile layout, elevation/terrain for every field
or laboratory soil tests, so the dashboard intentionally avoids claiming yield impact or
prescribing rates. The strongest defensible actions are to verify limiting soil properties
with sampling, diversify continuous-corn fields where economics allow, prioritize heat and
water management in Nebraska, and close the NDVI coverage gap.

### 4.6 Sampling plan: eight fields justify zone sampling; 22 are partial soil-only

Using the fixed absolute split, **8 of 30 fields** score ≥60 and are assigned zone sampling
(1 field, `ia-r6`, at score ≥80 gets 3 zones; 7 fields get 2 zones): `ia-r1` (68.1),
`ia-r3` (64.2), `ia-r5` (75.0), `ia-r6` (83.1), `ia-r8` (70.9), `ia-r9` (78.5), `il-r5`
(60.5) and `il-r10` (61.9). The remaining **22 fields** are below 60 and get one simple
composite sample. **22 of 30 fields** (all Nebraska fields plus Iowa/Illinois fields 5–10)
have no real Sentinel-2 NDVI and are tagged **“Partial — soil only; NDVI unavailable.”** The
mixed-field score mean is **47.9** (range 8.0 on `ne-r4` to 83.1 on `ia-r6`). Highest-scoring
fields generally combine large soil-property contrast or diverse map units with real crop
health spread; Nebraska fields score low on soil-mix variability despite being partial.
Sampling priority is intentionally separate: 13 fields are High priority from soil check-in
flags even though some are simple-sample designs, because design (how to sample) and urgency
(which constraint to check first) answer different questions.

### 4.7 Spray window and check-in: short windows overlap the Nebraska watchlist

Five-year mean Apr–Oct weather-suitable spray days are **Illinois 73.0**, **Iowa 60.0** and
**Nebraska 57.4**, with September the best month overall (Illinois averages 16.0 suitable
days in September; Iowa 12.4; Nebraska 11.8). The watchlist counts are **IA 9** (all poor
drainage), **IL 7** (2 low organic matter, 6 low Soil Health Score, 2 low peak NDVI) and
**NE 10** (all 10 low organic matter, 7 low Soil Health Score). Nebraska's narrower spray
window coincides with a full watchlist driven by low organic matter and low soil scores,
which is consistent with its heat/water exposure and low-OM soils but is **screening, not
causal**: the weather is gridded at field centroids, the thresholds are generic, the
spray-day count is farm-level and no management or yield data are present. The check-in
view makes the trade-off visible without turning it into a prescription.

---

## 5. Reproduction, validation and known limitations

### Reproducing the build

From the repository root, using the data-pipeline virtualenv:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"
SKILL=my-farm-advisor/dashboard/row-crop-intelligence/src/row_crop_dashboard.py
"$PY" "$SKILL" --grower all --check-inputs
"$PY" "$SKILL" --grower all --build
"$PY" "$SKILL" --grower all --serve --port 8050
"$PY" "$SKILL" --grower all --export-html
```

For a single grower, replace `--grower all` with `--grower ia-grower-01` (or any runtime
slug, comma-separated/repeated slugs). The output directory is
`.../derived/dashboards/row-crop-intelligence/<scope-slug>/latest/`; `all-growers` is used
for multiple growers. The repository root README lists dependencies and commands.

### Checks performed for this deliverable

- Input contract validation passed: 30 fields across 3 growers, 5 complete weather seasons
  (150 field-years), 30/30 SSURGO soil summaries, CDL 2019–2023 with 30 rotation rows, and
  optional Sentinel-2 coverage on 8 fields (245 in-season scenes).
- Runtime build wrote all core tables, boundaries, manifest and per-grower printable
  check-ins under `all-growers/latest/`; the manifest records 30 input-boundary features,
  5 weather years, 5 CDL years, 30 output field rows, 30 sampling rows, 105 spray-month
  rows, 150 weather rows, 8 covered NDVI fields, and hashes for per-field soil-type
  GeoJSON and full SSURGO inputs. `field_summary.csv` has 30 rows with no missing soil,
  climate or sampling-score values.
- Score arithmetic was checked against the documented weights and fixed bands, and key
  aggregates (field counts, acres, climate means, soil ranges, NDVI coverage) were
  recomputed independently from source tables.
- The Dash server was started with the skill CLI; `/`, `_dash-layout`, `_dash-dependencies`,
  both stylesheet assets and `/printable-checkin/<grower>` returned HTTP 200. The main
  callback now returns 28 output properties and the map callback 3 (including chart height
  styles, map style, sampling sheet, spray chart and check-in pages) with no server errors;
  filtered tables and check-ins follow the selected grower scope.
- The served app was opened in headless Chromium (Playwright) at 1440×950: all 9 Plotly
  charts rendered at their intended heights with no console errors or page errors. The map
  defaulted to Mixed-field sampling score with zone/simple legend entries and hover partial
  labels; the sampling table showed all 30 fields; three grower check-in pages rendered; the
  printable check-in route returned the standalone HTML; changing the grower to Nebraska
  reduced to one check-in, updated spray insight and map insight and showed all 10 fields as
  partial soil-only; changing the year to 2023 updated spray-day context. The page was also
  checked at 390×844 mobile width with no horizontal overflow after the responsive CSS order
  fix.
- The static export was opened directly from `file://` in headless Chromium at 1440×950
  and 390×844 with no console/page errors, failed requests or horizontal overflow: 9 Plotly
  charts, 30 sampling and 30 field rows, sorted/searchable tables, grower/year filters,
  map metric switching, check-in pages and printable check-in links (served as embedded
  blob pages) all worked offline. The export command is documented in the skill GUIDE and
  root README.
- Repository validation (`bash scripts/validate.sh`) and the commit-scope guard
  (`scripts/check-commit-scope.sh --range mine/assignment-3..HEAD`, since `final-project`
  builds on `assignment-3`) are run before submission; see the final submission note for
  their latest results.

### Known limitations

- **Browser verification:** the served layout was checked in headless Chromium at
  1440×950 and 390×844; touch devices and other browsers were not tested. On the map,
  labels overlap where fields are adjacent (for example `ne-r1`/`ne-r4` and
  `il-r1`/`il-r10`), so hover is the reliable way to read a specific field in dense clusters.
- **Sampling score is a screening design indicator:** 22 of 30 fields lack real NDVI and are
  scored soil-only/partial; soil component spreads depend on survey component data and
  weighted quantiles, and should be confirmed by field sampling. Fixed bands were chosen for
  transparent behavior rather than statistical optimization.
- **Spray-day counts are farm-level gridded-weather screening:** NASA POWER is interpolated
  at field centroids and averaged across each farm; thresholds are generic (product labels,
  nozzles, tank mixes and field trafficability vary), and comparison with stressed fields is
  not causal.
- **Check-in flags are prompts:** fixed thresholds (NDVI <0.65, OM <3.0%, poorly/very poorly
  drained, Soil Health Score <55) identify where to scout and sample, not treatment
  prescriptions; missing NDVI is shown as unavailable, not healthy or low.
- **NDVI coverage is partial and scene counts are uneven:** only Iowa/Illinois fields 1–4
  have scenes; the app does not impute missing values.
- **Weather is gridded:** within-farm climate differences are negligible, so climate
  insights focus on between-grower and between-year variation.
- **Soil data are survey summaries:** they capture field-level components but not
  within-field variability, sample date or lab fertility. Soil Health Score is a screening
  index only.
- **No yield, economics, management or tile-drainage data** are included, so no
  yield-response or cost-benefit claims are made.
- **Local development server:** `--serve` uses Dash's built-in server for a trusted
  workstation; it is not an authenticated public deployment. For shared hosting, run behind
  a production WSGI server and add authentication as appropriate.

---

## 6. AI usage documentation

The project used an **AI coding assistant** as a pair-programming, analysis-support and
documentation aid. AI was not used to invent field data, weather, soil values or NDVI; every
number displayed by the dashboard comes from the cached runtime layers or deterministic
calculations over them.

### Where AI assisted

- **Requirements and project framing:** parsing the final-project brief and turning the
  dashboard, skill, README and supplementary-document requirements into a concrete build
  checklist and grower-level feature scope.
- **Code structure:** proposing a clean separation between runtime data preparation
  (`dashboard_data.py`), CLI orchestration (`row_crop_dashboard.py`), chart/calculation
  builders (`dashboard_charts.py`), reusable UI pieces (`dashboard_components.py`) and the
  Dash app/callbacks (`dashboard_app.py`).
- **Dashboard implementation:** drafting the Dash layout and callback wiring, Plotly soil
  stacked-bar/scatter/crop-mix/trend/bubble/heatmap figures, the shared-scale grower map
  panels with Albers USA projection, and the responsive CSS assets.
- **Analytical and visualization suggestions:** proposing the fixed-band Soil Health Score,
  component-contribution stacked bar, partial-coverage NDVI heatmap, clear map legend/
  coordinate note, and generated findings/action cards tied to filters rather than hard-coded
  field names.
- **Debugging:** identifying and correcting implementation issues during development—for
  example Plotly geo subplot zoom and aspect details, preventing chart heights from
  collapsing inside CSS-grid cards, rendering weather definition labels as separate cards,
  matching Dash callback output lists to the registered dependencies, verifying the served
  map metric selector, fixing CSS asset order so mobile media queries win over base rules,
  and keeping the check-in thresholds/drainage classes consistent across data, manifest,
  app and printable HTML.
- **Storyline extensions:** proposing and implementing the fixed-band mixed-field sampling
  score (soil property contrast + inverse-Simpson soil-type diversity + NDVI spread),
  zone-vs-simple sampling design separated from urgency, partial-NDVI tagging, farm-day
  spray-window counts compared with stressed fields, and shared in-app/printable grower
  check-ins, with formulas, thresholds, coverage and limitations mirrored in the manifest,
  skill docs, READMEs and this report.
- **Documentation drafting:** helping write `GUIDE.md`, local `AGENTS.md`, README
  instructions and this supplementary narrative, then checking factual consistency against
  the built manifest and tables.

### Verification performed on AI-assisted work

AI output was treated as a draft and checked against the actual runtime and application:

1. `--check-inputs` was run for all-grower and every single-grower scope and printed
   explicit PASS lines for boundaries, weather, soil, crop rotation and optional NDVI,
   including validation of per-field soil-type GeoJSON, full SSURGO tables and daily
   spray-window weather columns.
2. Full and single-grower builds were executed; generated CSV/GeoJSON/HTML/manifest files
   were inspected for row counts, field coverage, ranges, warnings, flag counts, spray-day
   counts and internally consistent formulas/thresholds.
3. Dashboard figures and callbacks were constructed and exercised for all-grower and
   single-grower scopes, with map metrics switched and HTTP requests checked for server
   errors. The served app was opened in headless Chromium to verify 9 chart heights,
   absence of console/page errors, grower/year filter interactions, sampling design
   legend/hover and partial labels, the spray-window comparison, in-app/printable check-ins
   and desktop/mobile layout.
4. The data builder and metric definitions in this document were compared with the
   repository conventions and the generated manifest; all displayed demo statistics in this
   document come from the built `all-growers` artifacts.
5. Repository validation and commit-scope checks were used to confirm no runtime data or
   oversized generated assets entered Git.

### Responsible-use note

The AI assistant does not replace the grower, agronomist or analyst. Agronomic thresholds
and interpretation should be reviewed against local extension guidance, current soil tests
and the operation's economics. The dashboard is explicitly a **screening and decision-support
tool**: it tells the user where to look next and why, and it states its data coverage and
limitations rather than presenting imputed or overconfident answers.

