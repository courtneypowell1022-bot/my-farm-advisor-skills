# Local Instructions

## Purpose

This folder owns the field-season-storyline workflow: one aligned
NDVI and weather dashboard per field-year.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly asks
for a broader skill change. Do not change parent `SKILL.md`, sibling EDA
workflows, or root policy from a subskill task unless explicitly requested.

## Read nearby docs first

Read `GUIDE.md` first. If routing context is needed, read `../INDEX.md` and
`../../SKILL.md`.

## Local validation

Run `./scripts/validate.sh` from the repository root after structural changes.
Run `--check-inputs` against the runtime before a full build:

```bash
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/field-season-storyline/src/field_season_storyline.py \
  --field ia-r3 --year 2023 --check-inputs
```

Check any built figure stays inside the repository file budget:

```bash
find "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/derived/eda/field-season-storyline" \
  -name 'dashboard.png' -size +100k
```

No output means every image is under 100 KB.

## Report boundary

This workflow emits one dashboard, a metrics JSON, and an events CSV per
field-year. Do not add report prose or HTML here; committed snapshots live under
`reports/assignment-3/`.

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
