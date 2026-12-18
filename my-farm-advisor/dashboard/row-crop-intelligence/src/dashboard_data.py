#!/usr/bin/env python3
"""Grower-level data preparation for the Row Crop Intelligence dashboard.

The builder reads the approved data-pipeline runtime and writes analysis-ready
tables, a boundary GeoJSON, and a provenance manifest under:

  ${DATA_PIPELINE_DATA_ROOT}/data-pipeline/derived/dashboards/
      row-crop-intelligence/<scope>/latest/

It works for one grower (all fields on all of that grower's farms) or for every
grower in the runtime. Raw pipeline inputs under ``growers/`` are never modified.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

SKILL_NAME = "row-crop-intelligence"
SKILL_VERSION = "1.0.0"

SEASON_START = (4, 1)
SEASON_END = (10, 31)
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0

# Transparent, fixed-threshold screening index. Weights sum to 1.0.
SOIL_WEIGHTS = {
    "om": 0.30,
    "ph": 0.20,
    "cec": 0.20,
    "awc": 0.15,
    "drainage": 0.15,
}
SOIL_COMPONENT_LABELS = {
    "om": "Organic matter",
    "ph": "pH",
    "cec": "CEC",
    "awc": "Available water capacity",
    "drainage": "Drainage",
}
DRAINAGE_SCORES = {
    "well drained": 100.0,
    "moderately well drained": 85.0,
    "somewhat poorly drained": 65.0,
    "poorly drained": 40.0,
    "very poorly drained": 20.0,
}
SOIL_SCORE_NOTE = (
    "0-100 screening index: organic matter 30% (1-8% linear), pH 20% "
    "(100 within 6.0-7.0, linear to 0 at 4.5 or 8.5), CEC 20% (5-35), "
    "available water capacity 15% (1.5-10 in), drainage 15% "
    "(well 100, moderately well 85, somewhat poor 65, poor 40, very poor 20)."
)


class DataError(RuntimeError):
    """Raised when the runtime data contract is missing or inconsistent."""


# ---------------------------------------------------------------------------
# paths and scope
# ---------------------------------------------------------------------------
def resolve_data_root(explicit: str | None = None) -> Path:
    if explicit:
        root = Path(explicit).expanduser()
    else:
        env = os.environ.get("DATA_PIPELINE_DATA_ROOT")
        root = Path(env).expanduser() if env else Path.home() / "my-farm-advisor-runtime"
    if not (root / "data-pipeline" / "growers").is_dir():
        raise DataError(
            f"no data-pipeline/growers under {root}; set DATA_PIPELINE_DATA_ROOT "
            "or pass --data-root"
        )
    return root


def output_dir(root: Path, scope_slug: str) -> Path:
    return (
        root
        / "data-pipeline"
        / "derived"
        / "dashboards"
        / SKILL_NAME
        / scope_slug
        / "latest"
    )


def resolve_growers(root: Path, requested: Sequence[str] | None) -> tuple[list[str], str]:
    growers_root = root / "data-pipeline" / "growers"
    available = sorted(
        p.name
        for p in growers_root.iterdir()
        if p.is_dir() and (p / "farms").is_dir()
    )
    if not available:
        raise DataError(f"no grower directories found under {growers_root}")

    tokens: list[str] = []
    if requested:
        for raw in requested:
            tokens.extend(part.strip() for part in str(raw).split(",") if part.strip())
    if not tokens or any(t.lower() in {"all", "*"} for t in tokens):
        selected = available
    else:
        selected = []
        for slug in tokens:
            if slug not in available:
                raise DataError(
                    f"grower {slug!r} not found under {growers_root}; "
                    f"available: {', '.join(available)}"
                )
            if slug not in selected:
                selected.append(slug)
    if not selected:
        raise DataError("no growers selected")
    scope_slug = selected[0] if len(selected) == 1 else "all-growers"
    return selected, scope_slug


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _natural_key(value: str) -> tuple[int, str]:
    match = re.search(r"(\d+)$", str(value))
    return (int(match.group(1)) if match else 10**9, str(value))


def _single_table(tables_dir: Path, pattern: str, label: str) -> Path:
    matches = sorted(p for p in tables_dir.glob(pattern) if p.is_file())
    if not matches:
        raise DataError(f"missing {label} table matching {pattern} under {tables_dir}")
    if len(matches) > 1:
        raise DataError(
            f"ambiguous {label} tables under {tables_dir}: "
            + ", ".join(p.name for p in matches)
        )
    return matches[0]


def _require_columns(df: pd.DataFrame, required: Iterable[str], label: str) -> None:
    missing = sorted(set(required) - set(df.columns))
    if missing:
        raise DataError(f"{label} is missing required columns: {', '.join(missing)}")


# ---------------------------------------------------------------------------
# soil scoring
# ---------------------------------------------------------------------------
def _linear_score(values: pd.Series, low: float, high: float) -> pd.Series:
    numeric = pd.to_numeric(values, errors="coerce").astype(float)
    return ((numeric - low) / (high - low) * 100.0).clip(lower=0.0, upper=100.0)


def score_soil_summary(raw: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of a SSURGO summary table with transparent component scores.

    The raw table is expected to contain ``avg_om_pct``, ``avg_ph``,
    ``avg_cec``, ``total_aws_inches`` and ``drainage_class``. Scores are fixed
    agronomic screening bands (not cohort percentiles) so adding fields does
    not change an existing field's score.
    """
    _require_columns(
        raw,
        ["field_id", "avg_om_pct", "avg_ph", "avg_cec", "total_aws_inches", "drainage_class"],
        "SSURGO summary",
    )
    out = raw.copy()
    om = pd.to_numeric(out["avg_om_pct"], errors="coerce")
    ph = pd.to_numeric(out["avg_ph"], errors="coerce")
    cec = pd.to_numeric(out["avg_cec"], errors="coerce")
    awc = pd.to_numeric(out["total_aws_inches"], errors="coerce")
    drainage = out["drainage_class"].astype(str).str.strip().str.lower()

    out["om_score"] = _linear_score(om, 1.0, 8.0)
    ph_below = ((ph - 4.5) / (6.0 - 4.5) * 100.0).clip(lower=0.0, upper=100.0)
    ph_above = ((8.5 - ph) / (8.5 - 7.0) * 100.0).clip(lower=0.0, upper=100.0)
    out["ph_score"] = np.where(ph.between(6.0, 7.0), 100.0, np.where(ph < 6.0, ph_below, ph_above))
    out["ph_score"] = pd.Series(out["ph_score"], index=out.index).fillna(50.0)
    out["cec_score"] = _linear_score(cec, 5.0, 35.0)
    out["awc_score"] = _linear_score(awc, 1.5, 10.0)
    out["drainage_score"] = drainage.map(DRAINAGE_SCORES).fillna(50.0)

    for key, weight in SOIL_WEIGHTS.items():
        out[f"{key}_pts"] = out[f"{key}_score"] * weight
    out["soil_health_score"] = sum(out[f"{key}_pts"] for key in SOIL_WEIGHTS)
    score_cols = [f"{key}_score" for key in SOIL_WEIGHTS]
    constraint_key = out[score_cols].idxmin(axis=1).str.replace("_score", "", regex=False)
    out["soil_constraint"] = constraint_key.map(SOIL_COMPONENT_LABELS)
    return out


# ---------------------------------------------------------------------------
# weather
# ---------------------------------------------------------------------------
def dry_spell_max_mm(values: Iterable[float], threshold_mm: float = 1.0) -> int:
    best = current = 0
    for value in values:
        if float(value) < threshold_mm:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best


def _load_farm_weather(
    tables_dir: Path,
    field_ids: list[str],
    required_days: int,
) -> tuple[pd.DataFrame, list[int], list[str], list[dict[str, Any]]]:
    path = _single_table(tables_dir, "*_weather_*.csv", "weather")
    df = pd.read_csv(path)
    _require_columns(
        df,
        ["field_id", "date", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"],
        f"weather table {path.name}",
    )
    df = df[df["field_id"].astype(str).isin(field_ids)].copy()
    if df.empty:
        raise DataError(f"weather table {path.name} has no rows for selected fields")
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["date"].isna().any():
        raise DataError(f"weather table {path.name} contains invalid dates")
    for col in ("T2M_MAX", "T2M_MIN", "PRECTOTCORR"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["year"] = df["date"].dt.year.astype(int)
    df["month"] = df["date"].dt.month
    df["day"] = df["date"].dt.day

    warnings: list[str] = []
    complete_years: list[int] = []
    for year in sorted(df["year"].unique().tolist()):
        expected = pd.date_range(date(year, *SEASON_START), date(year, *SEASON_END), freq="D")
        if len(expected) != required_days:
            complete = False
        else:
            sub = df[df["year"] == int(year)]
            counts = sub.groupby("field_id")["date"].nunique()
            complete = all(int(counts.get(fid, 0)) >= required_days for fid in field_ids)
        if complete:
            complete_years.append(int(year))
        else:
            warnings.append(
                f"weather year {year} ignored: incomplete Apr 1-Oct 31 coverage"
            )
    if not complete_years:
        raise DataError(f"weather table {path.name} has no complete growing-season year")

    season = df[df["year"].isin(complete_years)].copy()
    season["season_key"] = season["month"] * 100 + season["day"]
    season = season[
        (season["season_key"] >= SEASON_START[0] * 100 + SEASON_START[1])
        & (season["season_key"] <= SEASON_END[0] * 100 + SEASON_END[1])
    ].copy()
    season = season.dropna(subset=["T2M_MAX", "T2M_MIN", "PRECTOTCORR"])
    season["gdd"] = (
        (
            np.minimum(season["T2M_MAX"].astype(float), GDD_CAP_C)
            + np.maximum(season["T2M_MIN"].astype(float), GDD_BASE_C)
        )
        / 2.0
        - GDD_BASE_C
    ).clip(lower=0.0)

    rows: list[dict[str, Any]] = []
    for (field_id, year), group in season.groupby(["field_id", "year"], sort=True):
        group = group.sort_values("date")
        rows.append(
            {
                "field_id": str(field_id),
                "year": int(year),
                "gdd": float(group["gdd"].sum()),
                "precip_mm": float(group["PRECTOTCORR"].sum()),
                "hot_days": int((group["T2M_MAX"] >= 35.0).sum()),
                "wet_days": int((group["PRECTOTCORR"] >= 1.0).sum()),
                "dry_spell_max": dry_spell_max_mm(group["PRECTOTCORR"].tolist()),
                "avg_tmax": float(group["T2M_MAX"].mean()),
                "avg_tmin": float(group["T2M_MIN"].mean()),
                "season_days": int(len(group)),
            }
        )
    weather = pd.DataFrame(rows)
    if weather.empty:
        raise DataError(f"weather table {path.name} produced no growing-season rows")
    expected_pairs = {(fid, yr) for fid in field_ids for yr in complete_years}
    got_pairs = set(zip(weather["field_id"], weather["year"]))
    if expected_pairs - got_pairs:
        raise DataError(f"weather table {path.name} is missing field-year rows")
    return weather, complete_years, warnings, [
        {"layer": "weather", "relative_path": path, "sha256": _sha256(path)}
    ]


# ---------------------------------------------------------------------------
# crop history and rotation
# ---------------------------------------------------------------------------
def _load_farm_crops(
    tables_dir: Path,
    field_ids: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame, list[int], list[str], list[dict[str, Any]]]:
    cdl_files: list[tuple[int, Path]] = []
    for path in sorted(tables_dir.glob("*_cdl.csv")):
        match = re.search(r"_(\d{4})_cdl\.csv$", path.name)
        if not match or "composition" in path.name:
            continue
        cdl_files.append((int(match.group(1)), path))
    if not cdl_files:
        raise DataError(f"no annual CDL tables matching *_YYYY_cdl.csv under {tables_dir}")
    cdl_files.sort(key=lambda item: item[0])

    records: list[dict[str, Any]] = []
    years: list[int] = []
    for year, path in cdl_files:
        df = pd.read_csv(path)
        _require_columns(df, ["field_id", "crop_name", "pct"], f"CDL table {path.name}")
        df = df[df["field_id"].astype(str).isin(field_ids)].copy()
        missing = sorted(set(field_ids) - set(df["field_id"].astype(str)))
        if missing:
            raise DataError(f"CDL table {path.name} missing fields: {', '.join(missing)}")
        df["crop_name"] = df["crop_name"].astype(str).str.strip()
        df["pct"] = pd.to_numeric(df["pct"], errors="coerce").fillna(0.0).clip(lower=0.0)
        years.append(year)
        for field_id, group in df.groupby(df["field_id"].astype(str), sort=False):
            total = float(group["pct"].sum())
            if total <= 0:
                raise DataError(f"CDL table {path.name} has zero percent total for {field_id}")
            names = group["crop_name"].str.lower()
            corn_mask = names.eq("corn")
            soy_mask = names.str.startswith("soybean")
            corn_pct = float(group.loc[corn_mask, "pct"].sum() / total * 100.0)
            soy_pct = float(group.loc[soy_mask, "pct"].sum() / total * 100.0)
            other_pct = max(0.0, 100.0 - corn_pct - soy_pct)
            top_row = group.sort_values(["pct", "crop_name"], ascending=[False, True]).iloc[0]
            records.append(
                {
                    "field_id": field_id,
                    "year": int(year),
                    "dominant_crop": str(top_row["crop_name"]),
                    "dominant_share_pct": float(top_row["pct"]),
                    "corn_pct": corn_pct,
                    "soybean_pct": soy_pct,
                    "other_pct": other_pct,
                    "crop_source": str(top_row.get("crop_source", "cdl")),
                }
            )
    crop_mix = pd.DataFrame(records)

    rotation_path = _single_table(tables_dir, "*_crop_rotation.csv", "crop rotation")
    rotation = pd.read_csv(rotation_path)
    _require_columns(
        rotation,
        [
            "field_id",
            "rotation_sequence",
            "crop_diversity",
            "corn_years",
            "soybean_years",
        ],
        f"crop rotation table {rotation_path.name}",
    )
    rotation = rotation[rotation["field_id"].astype(str).isin(field_ids)].copy()
    missing_rot = sorted(set(field_ids) - set(rotation["field_id"].astype(str)))
    if missing_rot:
        raise DataError(
            f"crop rotation table {rotation_path.name} missing fields: {', '.join(missing_rot)}"
        )
    rotation["crop_diversity"] = pd.to_numeric(rotation["crop_diversity"], errors="coerce")
    rotation["corn_years"] = pd.to_numeric(rotation["corn_years"], errors="coerce")
    rotation["soybean_years"] = pd.to_numeric(rotation["soybean_years"], errors="coerce")
    history_years = (
        pd.to_numeric(rotation.get("history_years"), errors="coerce")
        if "history_years" in rotation.columns
        else pd.Series(rotation["corn_years"] + rotation["soybean_years"])
    )
    rotation["history_years"] = history_years.fillna(
        rotation["corn_years"] + rotation["soybean_years"]
    )
    rotation["continuous_corn"] = (
        (rotation["corn_years"] >= rotation["history_years"])
        & (rotation["history_years"] > 0)
    )
    rotation["single_crop"] = rotation["crop_diversity"].fillna(0) == 1
    inputs = [
        {"layer": "cdl", "relative_path": path, "sha256": _sha256(path)}
        for _, path in cdl_files
    ]
    inputs.append(
        {"layer": "crop_rotation", "relative_path": rotation_path, "sha256": _sha256(rotation_path)}
    )
    return crop_mix, rotation, sorted(set(years)), [], inputs


# ---------------------------------------------------------------------------
# NDVI scene aggregation (optional coverage)
# ---------------------------------------------------------------------------
def _scene_list(sentinel_root: Path, year: int) -> list[tuple[date, Path]]:
    year_dir = sentinel_root / str(year)
    if not year_dir.is_dir():
        return []
    scenes: list[tuple[date, Path]] = []
    for child in sorted(year_dir.iterdir()):
        if not child.is_dir():
            continue
        match = re.search(r"_(\d{8})$", child.name)
        if not match:
            continue
        raw = match.group(1)
        try:
            scene_date = date(int(raw[:4]), int(raw[4:6]), int(raw[6:8]))
        except ValueError:
            continue
        if not (
            date(scene_date.year, *SEASON_START)
            <= scene_date
            <= date(scene_date.year, *SEASON_END)
        ):
            continue
        scenes.append((scene_date, child))
    return scenes


def _pair_scene_coverage(field_dir: Path, allowed_years: Iterable[int]) -> int:
    sentinel_root = field_dir / "satellite" / "sentinel"
    count = 0
    for year in allowed_years:
        for _, scene_dir in _scene_list(sentinel_root, int(year)):
            if any(scene_dir.glob("*_ndvi.tif")):
                count += 1
    return count


def _read_ndvi_scene(ndvi_path: Path, boundary_geometry: dict[str, Any]) -> tuple[float, float, float] | None:
    import rasterio
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import transform_geom

    with rasterio.open(ndvi_path) as src:
        geometry = transform_geom("OGC:CRS84", src.crs, boundary_geometry)
        try:
            out, _ = rio_mask(src, [geometry], crop=False, filled=True, nodata=np.nan)
            values = np.ma.masked_invalid(out[0]).compressed()
        except Exception:
            values = src.read(1, masked=True).compressed()
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if values.size == 0:
        return None
    p10, p90 = np.percentile(values, (10, 90))
    return float(values.mean()), float(p10), float(p90)


def _load_field_ndvi(
    root: Path,
    field_dir: Path,
    grower: str,
    farm: str,
    state: str,
    field_id: str,
    boundary_geometry: dict[str, Any],
    allowed_years: Iterable[int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sentinel_root = field_dir / "satellite" / "sentinel"
    rows: list[dict[str, Any]] = []
    inputs: list[dict[str, Any]] = []
    for year in sorted(int(y) for y in allowed_years):
        for scene_date, scene_dir in _scene_list(sentinel_root, year):
            ndvi_files = sorted(scene_dir.glob("*_ndvi.tif"))
            if not ndvi_files:
                continue
            ndvi_path = ndvi_files[0]
            stats = _read_ndvi_scene(ndvi_path, boundary_geometry)
            if stats is None:
                continue
            mean_value, p10, p90 = stats
            rows.append(
                {
                    "grower": grower,
                    "farm": farm,
                    "state": state,
                    "field_id": field_id,
                    "year": year,
                    "date": scene_date.isoformat(),
                    "mean_ndvi": mean_value,
                    "p10_ndvi": p10,
                    "p90_ndvi": p90,
                }
            )
            inputs.append(
                {
                    "layer": "ndvi",
                    "relative_path": _rel(root, ndvi_path),
                    "sha256": _sha256(ndvi_path),
                }
            )
    return rows, inputs


def summarise_ndvi_field_year(timeseries: pd.DataFrame) -> pd.DataFrame:
    if timeseries.empty:
        return timeseries.copy()
    rows: list[dict[str, Any]] = []
    for keys, group in timeseries.groupby(
        ["grower", "farm", "state", "field_id", "year"], sort=True
    ):
        grower, farm, state, field_id, year = keys
        sorted_group = group.sort_values("date")
        peak_row = sorted_group.loc[sorted_group["mean_ndvi"].idxmax()]
        rows.append(
            {
                "grower": grower,
                "farm": farm,
                "state": state,
                "field_id": field_id,
                "year": int(year),
                "scene_count": int(len(sorted_group)),
                "seasonal_mean_ndvi": float(sorted_group["mean_ndvi"].mean()),
                "peak_ndvi": float(peak_row["mean_ndvi"]),
                "peak_date": str(peak_row["date"]),
                "min_scene_ndvi": float(sorted_group["mean_ndvi"].min()),
                "max_scene_ndvi": float(sorted_group["mean_ndvi"].max()),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# base workspace
# ---------------------------------------------------------------------------
@dataclass
class BaseWorkspace:
    root: Path
    scope_slug: str
    selected_growers: list[str]
    growers: list[dict[str, Any]]
    fields: pd.DataFrame
    soil: pd.DataFrame
    weather: pd.DataFrame
    weather_years: list[int]
    crop_mix: pd.DataFrame
    rotation: pd.DataFrame
    cdl_years: list[int]
    boundaries_geojson: dict[str, Any]
    field_dirs: dict[str, Path]
    field_geometries: dict[str, dict[str, Any]]
    input_files: list[dict[str, Any]]
    warnings: list[str]
    ndvi_coverage: dict[str, int] = field(default_factory=dict)


def _load_boundaries(
    root: Path,
    grower: dict[str, Any],
    farm: dict[str, Any],
    warnings: list[str],
) -> tuple[pd.DataFrame, list[dict[str, Any]], list[dict[str, Any]]]:
    import geopandas as gpd

    farm_dir = farm["path"]
    field_dir_map: dict[str, Path] = {}
    for candidate in sorted((farm_dir / "fields").glob("*")):
        if candidate.is_dir() and (candidate / "boundary" / "field_boundary.geojson").exists():
            field_dir_map[candidate.name] = candidate

    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    features: list[dict[str, Any]]
    input_files: list[dict[str, Any]] = []
    if boundary_path.exists():
        gdf = gpd.read_file(boundary_path)
        input_files.append(
            {"layer": "boundary", "relative_path": _rel(root, boundary_path), "sha256": _sha256(boundary_path)}
        )
    else:
        feature_records = []
        for field_id, field_dir in sorted(field_dir_map.items(), key=lambda item: _natural_key(item[0])):
            path = field_dir / "boundary" / "field_boundary.geojson"
            doc = _read_json(path)
            if doc.get("type") == "FeatureCollection":
                items = doc.get("features", [])
            elif doc.get("type") == "Feature":
                items = [doc]
            else:
                items = [{"type": "Feature", "properties": {}, "geometry": doc}]
            for item in items:
                props = dict(item.get("properties") or {})
                props.setdefault("field_id", field_id)
                feature_records.append(
                    {"type": "Feature", "properties": props, "geometry": item.get("geometry")}
                )
        if not feature_records:
            raise DataError(f"no field boundaries found for {grower['slug']} {farm['slug']}")
        gdf = gpd.GeoDataFrame.from_features(feature_records, crs="EPSG:4326")
        warnings.append(
            f"{grower['slug']}/{farm['slug']}: used per-field boundaries as fallback"
        )
    if gdf.empty:
        raise DataError(f"empty boundary layer for {grower['slug']} {farm['slug']}")
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    gdf = gdf.to_crs("EPSG:4326")
    if "field_id" not in gdf.columns:
        raise DataError(f"boundary layer for {grower['slug']} {farm['slug']} lacks field_id")
    gdf["field_id"] = gdf["field_id"].astype(str)

    # Compute centroids in CONUS equal-area, then return to lon/lat.
    try:
        centroids = gdf.to_crs("EPSG:5070").geometry.centroid.to_crs("EPSG:4326")
    except Exception:
        centroids = gdf.geometry.centroid
    centroid_lon = centroids.x.astype(float).tolist()
    centroid_lat = centroids.y.astype(float).tolist()
    projected = gdf.to_crs("EPSG:5070") if gdf.crs is not None else gdf
    computed_acres = (projected.geometry.area.astype(float) * 0.0002471053814671653).tolist()

    records: list[dict[str, Any]] = []
    features = []
    for idx, (_, row) in enumerate(gdf.iterrows()):
        field_id = str(row["field_id"])
        geometry = row.geometry
        if geometry is None or geometry.is_empty:
            raise DataError(f"empty geometry for field {field_id}")
        geom_dict = geometry.__geo_interface__
        props = {str(k): (None if pd.isna(v) else v) for k, v in row.items() if k != "geometry"}
        raw_area = props.get("area_acres")
        try:
            area_acres = float(raw_area)
            if not math.isfinite(area_acres) or area_acres <= 0:
                raise ValueError
        except (TypeError, ValueError):
            area_acres = float(computed_acres[idx])
            warnings.append(
                f"{field_id}: boundary area_acres missing or invalid; computed from geometry"
            )
        county = props.get("county") if props.get("county") not in (None, "") else "Unspecified"
        state = props.get("state") if props.get("state") not in (None, "") else farm["state"]
        records.append(
            {
                "grower": grower["slug"],
                "grower_name": grower["display_name"],
                "farm": farm["slug"],
                "farm_name": farm["display_name"],
                "state": str(state),
                "county": str(county),
                "field_id": field_id,
                "area_acres": round(area_acres, 2),
                "centroid_lat": round(float(centroid_lat[idx]), 6),
                "centroid_lon": round(float(centroid_lon[idx]), 6),
                "boundary_crop": str(props.get("crop") or "").strip(),
                "boundary_year": None if props.get("year") in (None, "") else str(props.get("year")),
                "field_dir": str(field_dir_map.get(field_id, "")),
            }
        )
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "field_id": field_id,
                    "grower": grower["slug"],
                    "farm": farm["slug"],
                    "state": str(state),
                    "county": str(county),
                    "area_acres": round(area_acres, 2),
                },
                "geometry": geom_dict,
            }
        )
    fields = pd.DataFrame(records).sort_values(
        ["grower", "field_id"], key=lambda col: col.map(str)
    )
    fields["_sort"] = fields["field_id"].map(_natural_key)
    fields = fields.sort_values(["grower", "_sort"]).drop(columns=["_sort"]).reset_index(drop=True)
    return fields, features, input_files


def load_base_workspace(
    root: Path,
    requested_growers: Sequence[str] | None,
) -> BaseWorkspace:
    selected, scope_slug = resolve_growers(root, requested_growers)
    growers_root = root / "data-pipeline" / "growers"
    all_fields: list[pd.DataFrame] = []
    all_soil: list[pd.DataFrame] = []
    all_weather: list[pd.DataFrame] = []
    all_crop_mix: list[pd.DataFrame] = []
    all_rotation: list[pd.DataFrame] = []
    all_features: list[dict[str, Any]] = []
    all_inputs: list[dict[str, Any]] = []
    warnings: list[str] = []
    field_dirs: dict[str, Path] = {}
    field_geometries: dict[str, dict[str, Any]] = {}
    grower_meta: list[dict[str, Any]] = []
    weather_year_sets: list[set[int]] = []
    cdl_year_sets: list[set[int]] = []

    for grower_slug in selected:
        grower_dir = growers_root / grower_slug
        grower_json = _read_json(grower_dir / "grower.json")
        farm_dirs = sorted(p for p in (grower_dir / "farms").iterdir() if p.is_dir())
        if not farm_dirs:
            raise DataError(f"grower {grower_slug} has no farms under {grower_dir / 'farms'}")
        grower_record = {
            "slug": grower_slug,
            "display_name": str(
                grower_json.get("display_name") or grower_slug.replace("-", " ").title()
            ),
            "farms": [],
        }
        for farm_dir in farm_dirs:
            farm_json = _read_json(farm_dir / "farm.json")
            farm_slug = str(farm_json.get("farm_slug") or farm_dir.name)
            farm = {
                "slug": farm_slug,
                "display_name": str(farm_json.get("display_name") or farm_slug.replace("-", " ").title()),
                "state": str(farm_json.get("state") or ""),
                "country": str(farm_json.get("country") or "US"),
                "path": farm_dir,
            }
            tables_dir = farm_dir / "derived" / "tables"
            if not tables_dir.is_dir():
                raise DataError(f"missing derived tables directory: {tables_dir}")
            grower_stub = {
                "slug": grower_slug,
                "display_name": grower_record["display_name"],
            }
            fields, features, boundary_inputs = _load_boundaries(
                root, grower_stub, farm, warnings
            )
            field_ids = fields["field_id"].tolist()
            for _, row in fields.iterrows():
                field_dir = Path(row["field_dir"])
                if str(row["field_dir"]) and field_dir.is_dir():
                    field_dirs[row["field_id"]] = field_dir
                feature = next(f for f in features if f["properties"]["field_id"] == row["field_id"])
                field_geometries[row["field_id"]] = feature["geometry"]
            all_fields.append(fields)
            all_features.extend(features)
            all_inputs.extend(boundary_inputs)

            soil_path = _single_table(tables_dir, "*_ssurgo_summary.csv", "SSURGO soil summary")
            soil = pd.read_csv(soil_path)
            _require_columns(
                soil,
                [
                    "field_id",
                    "avg_om_pct",
                    "avg_ph",
                    "total_aws_inches",
                    "avg_cec",
                    "drainage_class",
                ],
                f"SSURGO summary {soil_path.name}",
            )
            soil = soil[soil["field_id"].astype(str).isin(field_ids)].copy()
            missing_soil = sorted(set(field_ids) - set(soil["field_id"].astype(str)))
            if missing_soil:
                raise DataError(
                    f"SSURGO summary {soil_path.name} is missing fields: "
                    f"{', '.join(missing_soil)}; refresh soil for {grower_slug}/{farm_slug}"
                )
            soil["grower"] = grower_slug
            soil["farm"] = farm_slug
            soil["state"] = farm["state"]
            soil_scored = score_soil_summary(soil)
            all_soil.append(soil_scored)
            all_inputs.append(
                {"layer": "soil", "relative_path": _rel(root, soil_path), "sha256": _sha256(soil_path)}
            )

            expected_days = (
                date(2024, *SEASON_END) - date(2024, *SEASON_START)
            ).days + 1
            weather, complete_years, weather_warnings, weather_inputs = _load_farm_weather(
                tables_dir, field_ids, required_days=expected_days
            )
            weather["grower"] = grower_slug
            weather["farm"] = farm_slug
            weather["state"] = farm["state"]
            all_weather.append(weather)
            weather_year_sets.append(set(complete_years))
            warnings.extend(f"{grower_slug}/{farm_slug}: {w}" for w in weather_warnings)
            all_inputs.extend(weather_inputs)

            crop_mix, rotation, cdl_years, crop_warnings, crop_inputs = _load_farm_crops(
                tables_dir, field_ids
            )
            crop_mix["grower"] = grower_slug
            crop_mix["farm"] = farm_slug
            crop_mix["state"] = farm["state"]
            rotation["grower"] = grower_slug
            rotation["farm"] = farm_slug
            rotation["state"] = farm["state"]
            all_crop_mix.append(crop_mix)
            all_rotation.append(rotation)
            cdl_year_sets.append(set(cdl_years))
            warnings.extend(f"{grower_slug}/{farm_slug}: {w}" for w in crop_warnings)
            all_inputs.extend(crop_inputs)

            grower_record["farms"].append(
                {
                    "slug": farm_slug,
                    "display_name": farm["display_name"],
                    "state": farm["state"],
                    "country": farm["country"],
                    "field_count": int(len(fields)),
                    "acres": round(float(fields["area_acres"].sum()), 2),
                    "fields": field_ids,
                }
            )
        grower_meta.append(grower_record)

    fields_df = pd.concat(all_fields, ignore_index=True)
    if fields_df["field_id"].duplicated().any():
        dups = sorted(fields_df.loc[fields_df["field_id"].duplicated(), "field_id"].unique())
        raise DataError(f"duplicate field_id values across selected growers: {', '.join(dups)}")

    soil_df = pd.concat(all_soil, ignore_index=True)
    weather_df = pd.concat(all_weather, ignore_index=True)
    crop_mix_df = pd.concat(all_crop_mix, ignore_index=True)
    rotation_df = pd.concat(all_rotation, ignore_index=True)

    # Keep only years common to every farm in scope.
    weather_years = sorted(set.intersection(*weather_year_sets)) if weather_year_sets else []
    cdl_years = sorted(set.intersection(*cdl_year_sets)) if cdl_year_sets else []
    if not weather_years:
        raise DataError("selected farms share no complete weather year")
    if not cdl_years:
        raise DataError("selected farms share no common CDL year")
    weather_df = weather_df[weather_df["year"].isin(weather_years)].copy()
    crop_mix_df = crop_mix_df[crop_mix_df["year"].isin(cdl_years)].copy()

    # Build field summary row per field.
    fields_clean = fields_df.drop(columns=["field_dir"]).copy()
    latest_cdl_year = max(cdl_years)
    latest_crop = crop_mix_df[crop_mix_df["year"] == latest_cdl_year][
        ["field_id", "dominant_crop", "dominant_share_pct"]
    ].rename(
        columns={
            "dominant_crop": "latest_cdl_crop",
            "dominant_share_pct": "latest_cdl_share_pct",
        }
    )
    fields_clean = fields_clean.merge(latest_crop, on="field_id", how="left")
    fields_clean["crop_matches_boundary"] = (
        fields_clean["boundary_crop"].str.strip().str.lower()
        == fields_clean["latest_cdl_crop"].fillna("").str.strip().str.lower()
    )

    soil_out = soil_df.copy()
    rename_soil = {
        "avg_om_pct": "soil_om_pct",
        "avg_ph": "soil_ph",
        "total_aws_inches": "soil_awc_in",
        "avg_cec": "soil_cec",
        "avg_clay_pct": "soil_clay_pct",
        "avg_sand_pct": "soil_sand_pct",
    }
    soil_out = soil_out.rename(columns=rename_soil)
    soil_base_cols = [
        "field_id",
        "soil_health_score",
        "soil_constraint",
        "soil_om_pct",
        "soil_ph",
        "soil_cec",
        "soil_awc_in",
        "soil_clay_pct",
        "soil_sand_pct",
        "dominant_soil",
        "drainage_class",
        "erosion_risk",
        "soil_source",
    ]
    soil_base_cols = [c for c in soil_base_cols if c in soil_out.columns]
    soil_for_fields = soil_out[soil_base_cols].drop_duplicates("field_id")
    fields_clean = fields_clean.merge(soil_for_fields, on="field_id", how="left")
    if fields_clean["soil_health_score"].isna().any():
        raise DataError("selected fields are missing soil_health_score after merge")

    rotation_rename = {
        "history_years": "rotation_history_years",
        "corn_years": "corn_years",
        "soybean_years": "soybean_years",
    }
    rot_keep = [
        "field_id",
        "rotation_sequence",
        "crop_diversity",
        "corn_years",
        "soybean_years",
        "continuous_corn",
        "single_crop",
    ]
    for optional in (
        "history_years",
        "predicted_next_crop",
        "predicted_following_crop",
        "rotation_confidence",
    ):
        if optional in rotation_df.columns:
            rot_keep.append(optional)
    rot_for_fields = rotation_df[rot_keep].rename(columns=rotation_rename).drop_duplicates(
        "field_id"
    )
    fields_clean = fields_clean.merge(rot_for_fields, on="field_id", how="left")
    if fields_clean["rotation_sequence"].isna().any():
        raise DataError("selected fields are missing crop rotation metadata after merge")

    weather_means = (
        weather_df.groupby("field_id", as_index=False)
        .agg(
            avg_gdd=("gdd", "mean"),
            avg_precip_mm=("precip_mm", "mean"),
            avg_hot_days=("hot_days", "mean"),
            avg_wet_days=("wet_days", "mean"),
            avg_dry_spell=("dry_spell_max", "mean"),
            weather_years_count=("year", "nunique"),
        )
    )
    fields_clean = fields_clean.merge(weather_means, on="field_id", how="left")
    if fields_clean["avg_precip_mm"].isna().any():
        raise DataError("selected fields are missing weather summaries after merge")

    fields_clean = fields_clean.sort_values(
        ["grower", "field_id"], key=lambda col: col.map(str)
    )
    fields_clean["_sort"] = fields_clean["field_id"].map(_natural_key)
    fields_clean = (
        fields_clean.sort_values(["grower", "_sort"]).drop(columns=["_sort"]).reset_index(drop=True)
    )

    boundaries_geojson = {"type": "FeatureCollection", "features": all_features}
    # Deterministic metadata: drop absolute path strings from the farm records.
    for grower in grower_meta:
        for farm in grower["farms"]:
            farm.pop("path", None)
    return BaseWorkspace(
        root=root,
        scope_slug=scope_slug,
        selected_growers=selected,
        growers=grower_meta,
        fields=fields_clean,
        soil=soil_out,
        weather=weather_df,
        weather_years=weather_years,
        crop_mix=crop_mix_df,
        rotation=rotation_df,
        cdl_years=cdl_years,
        boundaries_geojson=boundaries_geojson,
        field_dirs=field_dirs,
        field_geometries=field_geometries,
        input_files=all_inputs,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# check inputs
# ---------------------------------------------------------------------------
def count_ndvi_coverage(base: BaseWorkspace) -> dict[str, int]:
    coverage: dict[str, int] = {}
    for _, row in base.fields.iterrows():
        field_dir = base.field_dirs.get(row["field_id"])
        if field_dir is None:
            coverage[row["field_id"]] = 0
            continue
        coverage[row["field_id"]] = _pair_scene_coverage(field_dir, base.weather_years)
    return coverage


def print_input_report(base: BaseWorkspace, ndvi_coverage: dict[str, int]) -> dict[str, Any]:
    n_fields = len(base.fields)
    total_acres = float(base.fields["area_acres"].sum())
    n_soil = int(base.fields["soil_health_score"].notna().sum())
    ndvi_fields = sum(1 for v in ndvi_coverage.values() if v > 0)
    ndvi_scenes = sum(ndvi_coverage.values())
    print(f"Scope: {base.scope_slug} ({len(base.selected_growers)} grower(s), {n_fields} fields)")
    for grower in base.growers:
        for farm in grower["farms"]:
            print(
                f"  {grower['slug']}/{farm['slug']}: {farm['field_count']} fields, "
                f"{farm['acres']:,.1f} acres ({farm['state']})"
            )
    print(f"  Total acres: {total_acres:,.1f}")
    print(
        f"PASS boundary: {n_fields} fields, EPSG:4326, "
        f"{len(base.boundaries_geojson['features'])} features"
    )
    print(
        f"PASS weather: years {min(base.weather_years)}-{max(base.weather_years)} "
        f"({len(base.weather_years)} seasons), {len(base.weather)} field-years, "
        f"{n_fields} fields"
    )
    print(
        f"PASS soil: {n_soil}/{n_fields} fields with SSURGO summary and soil health score"
    )
    print(
        f"PASS crop: CDL years {min(base.cdl_years)}-{max(base.cdl_years)} "
        f"({len(base.cdl_years)} years), {len(base.rotation)} rotation rows, "
        f"{n_fields} fields"
    )
    print(
        f"OPTIONAL NDVI: {ndvi_fields}/{n_fields} fields have Sentinel-2 scenes "
        f"({ndvi_scenes} in-season scene files)"
    )
    if ndvi_fields < n_fields:
        print(
            "  note: the crop-health chart uses only fields with Sentinel-2 coverage; "
            "no synthetic values are created for uncovered fields"
        )
    for warning in base.warnings:
        print(f"WARN: {warning}")
    return {
        "field_count": n_fields,
        "total_acres": round(total_acres, 2),
        "soil_covered_fields": n_soil,
        "weather_years": base.weather_years,
        "cdl_years": base.cdl_years,
        "ndvi_covered_fields": ndvi_fields,
        "ndvi_scene_files": ndvi_scenes,
    }


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        number = float(value)
        return None if not math.isfinite(number) else number
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, float):
        return None if not math.isfinite(value) else value
    if value is pd.NA or value is pd.NaT:
        return None
    return value


def _round_frame(frame: pd.DataFrame, digits: int = 4) -> pd.DataFrame:
    out = frame.copy()
    for col in out.columns:
        if pd.api.types.is_float_dtype(out[col]):
            out[col] = out[col].astype(float).round(digits)
    return out


def _build_manifest(
    base: BaseWorkspace,
    ndvi_timeseries: pd.DataFrame,
    ndvi_year: pd.DataFrame,
    ndvi_covered_fields: list[str],
    ndvi_scene_files: int,
    output_path: Path,
    output_rows: dict[str, int],
) -> dict[str, Any]:
    fields = base.fields
    weather = base.weather
    ndvi_fields_df = fields[fields["field_id"].isin(ndvi_covered_fields)]
    by_grower: list[dict[str, Any]] = []
    for grower in base.growers:
        sub = fields[fields["grower"] == grower["slug"]]
        sub_weather = weather[weather["grower"] == grower["slug"]]
        sub_ndvi = ndvi_fields_df[ndvi_fields_df["grower"] == grower["slug"]]
        by_grower.append(
            {
                "grower": grower["slug"],
                "display_name": grower["display_name"],
                "state": sub["state"].mode().iloc[0] if not sub.empty else "",
                "field_count": int(len(sub)),
                "acres": round(float(sub["area_acres"].sum()), 2),
                "soil_health_score_mean": round(float(sub["soil_health_score"].mean()), 2),
                "soil_health_score_min": round(float(sub["soil_health_score"].min()), 2),
                "soil_health_score_max": round(float(sub["soil_health_score"].max()), 2),
                "avg_precip_mm": round(float(sub_weather["precip_mm"].mean()), 2),
                "avg_gdd": round(float(sub_weather["gdd"].mean()), 2),
                "avg_hot_days": round(float(sub_weather["hot_days"].mean()), 2),
                "continuous_corn_fields": sorted(
                    sub.loc[sub["continuous_corn"].fillna(False), "field_id"].tolist()
                ),
                "ndvi_covered_fields": int(len(sub_ndvi)),
                "mean_peak_ndvi": (
                    round(float(sub_ndvi["ndvi_peak_mean"].mean()), 4)
                    if not sub_ndvi.empty and sub_ndvi["ndvi_peak_mean"].notna().any()
                    else None
                ),
            }
        )

    yearly_climate: dict[str, dict[str, Any]] = {}
    for (grower, year), group in weather.groupby(["grower", "year"], sort=True):
        yearly_climate.setdefault(grower, {})[str(int(year))] = {
            "precip_mm": round(float(group["precip_mm"].mean()), 2),
            "gdd": round(float(group["gdd"].mean()), 2),
            "hot_days": round(float(group["hot_days"].mean()), 2),
        }

    covered_set = set(ndvi_covered_fields)
    uncovered_by_grower: dict[str, str] = {}
    for grower_slug in base.selected_growers:
        all_ids = fields.loc[fields["grower"] == grower_slug, "field_id"].tolist()
        n_cov = sum(1 for f in all_ids if f in covered_set)
        uncovered_by_grower[grower_slug] = f"{n_cov}/{len(all_ids)}"

    caveats = [
        "Soil Health Score is a transparent 0-100 screening index from SSURGO summary "
        "properties, not a lab fertility test or yield prediction.",
        "NASA POWER weather is gridded; fields on the same farm have nearly identical "
        "weather, so within-grower climate differences are small.",
        "CDL crop history covers 2019-2023; weather covers 2021-2025.",
        "Sentinel-2 NDVI is partial-coverage; it is shown only for fields with real "
        "in-scene data and is not imputed.",
        "Field boundaries are displayed in WGS84 with an Albers USA equal-area map view.",
    ]

    outputs = [
        {"file": name, "rows": int(rows)}
        for name, rows in output_rows.items()
    ]
    return {
        "skill": SKILL_NAME,
        "version": SKILL_VERSION,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "scope": {
            "slug": base.scope_slug,
            "label": (
                base.growers[0]["display_name"]
                if len(base.growers) == 1
                else f"All growers ({len(base.growers)})"
            ),
            "grower_count": len(base.growers),
            "growers": base.growers,
            "field_count": int(len(fields)),
            "total_acres": round(float(fields["area_acres"].sum()), 2),
        },
        "years": {
            "weather": base.weather_years,
            "cdl": base.cdl_years,
            "ndvi": sorted(int(y) for y in ndvi_year["year"].unique()) if not ndvi_year.empty else [],
        },
        "parameters": {
            "season": {"start": "04-01", "end": "10-31"},
            "gdd_base_c": GDD_BASE_C,
            "gdd_cap_c": GDD_CAP_C,
            "soil_weights": SOIL_WEIGHTS,
            "soil_score_note": SOIL_SCORE_NOTE,
            "drainage_scores": DRAINAGE_SCORES,
            "dry_spell_threshold_mm": 1.0,
            "ndvi_aggregation": (
                "Per field-year, Sentinel-2 scene means are clipped to the field "
                "boundary for Apr 1-Oct 31; seasonal mean is the unweighted mean "
                "of scene means and peak is the maximum scene mean."
            ),
        },
        "coverage": {
            "fields_with_soil": int(fields["soil_health_score"].notna().sum()),
            "fields_with_weather": int(fields["avg_precip_mm"].notna().sum()),
            "fields_with_crop_rotation": int(fields["rotation_sequence"].notna().sum()),
            "fields_with_ndvi": int(len(ndvi_covered_fields)),
            "ndvi_fields_by_grower": uncovered_by_grower,
            "ndvi_scene_files": int(ndvi_scene_files),
            "ndvi_covered_field_ids": sorted(ndvi_covered_fields, key=_natural_key),
        },
        "key_metrics": {
            "soil_health_score": {
                "mean": round(float(fields["soil_health_score"].mean()), 2),
                "min": round(float(fields["soil_health_score"].min()), 2),
                "max": round(float(fields["soil_health_score"].max()), 2),
                "lowest_field": str(
                    fields.loc[fields["soil_health_score"].idxmin(), "field_id"]
                ),
                "highest_field": str(
                    fields.loc[fields["soil_health_score"].idxmax(), "field_id"]
                ),
            },
            "weather": {
                "precip_mm_mean": round(float(weather["precip_mm"].mean()), 2),
                "gdd_mean": round(float(weather["gdd"].mean()), 2),
                "hot_days_mean": round(float(weather["hot_days"].mean()), 2),
            },
            "crop_rotation": {
                "continuous_corn_fields": sorted(
                    fields.loc[fields["continuous_corn"].fillna(False), "field_id"].tolist(),
                    key=_natural_key,
                ),
                "diverse_fields": int((~fields["single_crop"].fillna(False)).sum()),
            },
            "ndvi": {
                "covered_fields": int(len(ndvi_covered_fields)),
                "mean_peak_ndvi": (
                    round(float(ndvi_fields_df["ndvi_peak_mean"].mean()), 4)
                    if not ndvi_fields_df.empty
                    and ndvi_fields_df["ndvi_peak_mean"].notna().any()
                    else None
                ),
                "ndvi_years": (
                    sorted(int(y) for y in ndvi_year["year"].unique()) if not ndvi_year.empty else []
                ),
            },
            "by_grower": by_grower,
            "yearly_climate_by_grower": yearly_climate,
        },
        "caveats": caveats,
        "warnings": base.warnings,
        "inputs": [
            {
                "layer": item["layer"],
                "relative_path": _rel(base.root, Path(item["relative_path"])),
                "sha256": item["sha256"],
            }
            for item in base.input_files
        ],
        "outputs": outputs,
        "column_notes": {
            "field_summary.csv": (
                "One row per field: location, acres, 2023 CDL crop, soil properties and "
                "Soil Health Score, rotation summary, 5-year weather means, and NDVI "
                "summaries where Sentinel-2 coverage exists."
            ),
            "soil_health.csv": (
                "SSURGO raw properties, normalized component scores, weighted point "
                "contributions, total Soil Health Score, and lowest-scoring constraint."
            ),
            "weather_field_year.csv": (
                "One row per field and growing season (Apr 1-Oct 31): GDD base 10 C cap "
                "30 C, precipitation, hot days >=35 C, wet days >=1 mm, longest dry spell."
            ),
            "crop_mix.csv": (
                "One row per field and CDL year: dominant crop, corn/soybean/other "
                "shares (normalized to 100%), and source."
            ),
            "ndvi_year.csv": (
                "One row per field-year with Sentinel-2 coverage: scene count, seasonal "
                "mean NDVI, peak NDVI, peak date."
            ),
            "ndvi_timeseries.csv": (
                "Scene-level clipped Sentinel-2 NDVI statistics (mean, p10, p90)."
            ),
            "boundaries.geojson": (
                "Selected field boundaries in WGS84 with field, grower, farm, state, "
                "county, and acreage properties for the dashboard map."
            ),
        },
        "artifact_directory": str(output_path),
    }


def build_dashboard(
    root: Path,
    requested_growers: Sequence[str] | None = None,
    load_ndvi: bool = True,
) -> tuple[Path, dict[str, Any], BaseWorkspace]:
    base = load_base_workspace(root, requested_growers)
    out = output_dir(root, base.scope_slug)
    out.mkdir(parents=True, exist_ok=True)

    ndvi_timeseries = pd.DataFrame(
        columns=[
            "grower",
            "farm",
            "state",
            "field_id",
            "year",
            "date",
            "mean_ndvi",
            "p10_ndvi",
            "p90_ndvi",
        ]
    )
    ndvi_year = ndvi_timeseries.copy()
    ndvi_inputs: list[dict[str, Any]] = []
    ndvi_covered: list[str] = []
    ndvi_scene_files = 0
    if load_ndvi:
        ts_rows: list[dict[str, Any]] = []
        for _, row in base.fields.iterrows():
            field_id = row["field_id"]
            field_dir = base.field_dirs.get(field_id)
            geometry = base.field_geometries.get(field_id)
            if field_dir is None or geometry is None:
                continue
            rows, inputs = _load_field_ndvi(
                base.root,
                field_dir,
                row["grower"],
                row["farm"],
                row["state"],
                field_id,
                geometry,
                base.weather_years,
            )
            if rows:
                ndvi_covered.append(field_id)
                ndvi_scene_files += len(rows)
                ts_rows.extend(rows)
                ndvi_inputs.extend(inputs)
        if ts_rows:
            ndvi_timeseries = pd.DataFrame(ts_rows)
            ndvi_year = summarise_ndvi_field_year(ndvi_timeseries)
        else:
            ndvi_timeseries = pd.DataFrame(columns=ndvi_timeseries.columns)
            ndvi_year = ndvi_timeseries.copy()

    # Merge NDVI summaries into the field table.
    fields = base.fields.copy()
    fields["has_ndvi"] = fields["field_id"].isin(ndvi_covered)
    if not ndvi_year.empty:
        ndvi_field = (
            ndvi_year.groupby("field_id", as_index=False)
            .agg(
                ndvi_season_mean=("seasonal_mean_ndvi", "mean"),
                ndvi_peak_mean=("peak_ndvi", "mean"),
                ndvi_peak_min=("peak_ndvi", "min"),
                ndvi_peak_max=("peak_ndvi", "max"),
                ndvi_scene_count=("scene_count", "sum"),
            )
        )
        fields = fields.merge(ndvi_field, on="field_id", how="left")
    else:
        for col in (
            "ndvi_season_mean",
            "ndvi_peak_mean",
            "ndvi_peak_min",
            "ndvi_peak_max",
            "ndvi_scene_count",
        ):
            fields[col] = np.nan
    base.fields = fields

    soil_health_path = out / "soil_health.csv"
    field_summary_path = out / "field_summary.csv"
    weather_path = out / "weather_field_year.csv"
    crop_mix_path = out / "crop_mix.csv"
    ndvi_year_path = out / "ndvi_year.csv"
    ndvi_timeseries_path = out / "ndvi_timeseries.csv"
    boundaries_path = out / "boundaries.geojson"
    manifest_path = out / "manifest.json"

    soil_out = base.soil.copy()
    soil_out = soil_out.sort_values(["grower", "field_id"], key=lambda col: col.map(str))
    soil_out["_sort"] = soil_out["field_id"].map(_natural_key)
    soil_out = (
        soil_out.sort_values(["grower", "_sort"]).drop(columns=["_sort"]).reset_index(drop=True)
    )
    _round_frame(soil_out).to_csv(soil_health_path, index=False)

    fields_out = fields.copy()
    fields_out["_sort"] = fields_out["field_id"].map(_natural_key)
    fields_out = (
        fields_out.sort_values(["grower", "_sort"]).drop(columns=["_sort"]).reset_index(drop=True)
    )
    _round_frame(fields_out).to_csv(field_summary_path, index=False)

    weather_out = base.weather.copy()
    weather_out["_sort"] = weather_out["field_id"].map(_natural_key)
    weather_out = (
        weather_out.sort_values(["grower", "_sort", "year"])
        .drop(columns=["_sort"])
        .reset_index(drop=True)
    )
    _round_frame(weather_out).to_csv(weather_path, index=False)

    crop_mix_out = base.crop_mix.copy()
    crop_mix_out["_sort"] = crop_mix_out["field_id"].map(_natural_key)
    crop_mix_out = (
        crop_mix_out.sort_values(["grower", "_sort", "year"])
        .drop(columns=["_sort"])
        .reset_index(drop=True)
    )
    _round_frame(crop_mix_out).to_csv(crop_mix_path, index=False)

    if ndvi_year.empty:
        ndvi_year_out = pd.DataFrame(
            columns=[
                "grower", "farm", "state", "field_id", "year", "scene_count",
                "seasonal_mean_ndvi", "peak_ndvi", "peak_date",
                "min_scene_ndvi", "max_scene_ndvi",
            ]
        )
    else:
        ndvi_year_out = ndvi_year.copy()
        ndvi_year_out["_sort"] = ndvi_year_out["field_id"].map(_natural_key)
        ndvi_year_out = (
            ndvi_year_out.sort_values(["grower", "_sort", "year"])
            .drop(columns=["_sort"])
            .reset_index(drop=True)
        )
    _round_frame(ndvi_year_out).to_csv(ndvi_year_path, index=False)
    _round_frame(ndvi_timeseries).to_csv(ndvi_timeseries_path, index=False)

    boundaries_path.write_text(
        json.dumps(_json_safe(base.boundaries_geojson), separators=(",", ":")),
        encoding="utf-8",
    )

    output_rows = {
        "field_summary.csv": len(fields_out),
        "soil_health.csv": len(soil_out),
        "weather_field_year.csv": len(weather_out),
        "crop_mix.csv": len(crop_mix_out),
        "ndvi_year.csv": len(ndvi_year_out),
        "ndvi_timeseries.csv": len(ndvi_timeseries),
        "boundaries.geojson": len(base.boundaries_geojson["features"]),
    }
    manifest = _build_manifest(
        base,
        ndvi_timeseries,
        ndvi_year_out,
        ndvi_covered,
        ndvi_scene_files,
        out,
        output_rows,
    )
    # Inputs hashed above cover the base layers; NDVI scene hashes are recorded
    # in the manifest inputs only when NDVI is loaded (the count stays small).
    base.input_files.extend(ndvi_inputs)
    manifest["inputs"] = [
        {
            "layer": item["layer"],
            "relative_path": _rel(base.root, Path(item["relative_path"])),
            "sha256": item["sha256"],
        }
        for item in base.input_files
    ]
    manifest_path.write_text(
        json.dumps(_json_safe(manifest), indent=2) + "\n", encoding="utf-8"
    )
    return out, manifest, base
