# Local Instructions

## Purpose

This folder owns the reusable grower-level Row Crop Intelligence dashboard
skill: runtime data preparation, Dash/Plotly application, styling and operating
documentation.

## Safe edit scope

Keep edits inside this folder and its children unless the user explicitly asks
for a broader skill change. Do not change parent routing docs, other workflows
or root policy from a subskill task without scope approval. Dashboard artifacts
must never be committed; raw and derived data stay under
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/`.

## Read nearby docs first

Read `GUIDE.md` first. For routing context read `../INDEX.md` and
`../../SKILL.md`. For project narrative read
`../../../reports/final-project/SUPPLEMENTARY_DASHBOARD_INFO.md`.

## Local validation

Run these from the repository root after meaningful changes:

```bash
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"
SKILL=my-farm-advisor/dashboard/row-crop-intelligence/src/row_crop_dashboard.py
"$PY" "$SKILL" --grower all --check-inputs
"$PY" "$SKILL" --grower all --build
bash scripts/validate.sh
scripts/check-commit-scope.sh --range mine/assignment-3..HEAD
```

Use the appropriate base branch for your feature branch; for this repository's
`final-project` branch the final-project-only diff is `mine/assignment-3..HEAD`.

Smoke-test the app over HTTP (`--serve`) and exercise the Dash callbacks for all
growers and at least one single-grower scope before shipping. Do not rely only
on static imports: callback output count, map figure JSON, filtered table rows
and browser/server errors all need to pass.

## Data and dashboard boundaries

- Never modify anything under `growers/`; read raw layers and write only to
  `derived/dashboards/row-crop-intelligence/<scope>/latest/`.
- Never synthesize NDVI values for fields without Sentinel-2 scenes.
- Keep soil thresholds, weights, GDD settings, season dates, sampling score
  bands/split, spray-day thresholds and check-in thresholds in
  `dashboard_data.py` and mirror them in the manifest; do not hide them in
  chart or check-in code.
- New runtime layers (per-field `soil/ssurgo_soil_types.geojson`, full SSURGO
  component tables, and daily `T2M`/`RH2M`/`WS10M` weather columns) must be
  validated and hashed; keep check-in payload logic in `dashboard_checkin.py`
  so the app and printable HTML share one source of truth.
- Every changed metric needs its formula/caveat updated in both `GUIDE.md` and
  the dashboard methods section.
- Use the runtime virtualenv; system Python does not have the geospatial stack.

## Local-delta-only reminder

This nested AGENTS.md records only instructions that differ from parent/root
files. Root-wide asset, vendor and validation policy lives in `../../../AGENTS.md`.
