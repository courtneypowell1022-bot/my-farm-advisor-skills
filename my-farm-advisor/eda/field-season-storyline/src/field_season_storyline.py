#!/usr/bin/env python3
"""field-season-storyline - aligned NDVI/weather dashboard for one field-year.

Builds a single four-panel dashboard per field-year on a shared Apr 1 - Oct 31
axis: Sentinel NDVI, daily precipitation, temperature and extremes, and
cumulative growing degree days.  Inputs are read from the approved data
pipeline; nothing is written outside the output directory.

Usage
-----
    python src/field_season_storyline.py --field ia-r3 --year 2023 --check-inputs
    python src/field_season_storyline.py --field ia-r3 --year 2023
    python src/field_season_storyline.py --field ia-r3 --all-years

Runtime root is $DATA_PIPELINE_DATA_ROOT, else ~/my-farm-advisor-runtime.

Outputs (per year):
    <out>/<field>/<year>/dashboard.png
    <out>/<field>/<year>/metrics.json
    <out>/<field>/<year>/events.csv
    <out>/<field>/<year>/cdl_<field>_<year>.csv   (raster-derived crop only)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

SKILL_NAME = "field-season-storyline"
SKILL_VERSION = "1.0.0"

# --- season and metric definitions -----------------------------------------
SEASON_START = (4, 1)
SEASON_END = (10, 31)
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
HEAVY_RAIN_MM = 25.0
HOT_C = 35.0
WARM_C = 30.0
COOL_C = 22.0
FROST_C = 0.0
DRY_MM = 1.0
DRY_SPELL_DAYS = 10
DRY_SEVERE_DAYS = 14
COOL_PERIOD_DAYS = 3
MIN_SCENES = 4
GAP_NOTE_DAYS = 21
# Repo policy caps a committed file at 100 KB (102,400 bytes). Target 100,000
# so every image keeps a small margin under the hard limit.
MAX_IMAGE_BYTES = 100_000

# NDVI change rules -- rates per day, because scene spacing is uneven.
NDVI_RAPID_RATE = 0.010
NDVI_SENESCENCE_RATE = -0.005
NDVI_PLATEAU_RATE = 0.003
NDVI_PLATEAU_MIN = 0.40
NDVI_END_LOW = 0.20
NDVI_DIP = 0.05

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

CROP_NAMES = {
    1: "Corn", 2: "Cotton", 3: "Rice", 4: "Sorghum", 5: "Soybeans",
    6: "Sunflower", 11: "Barley", 12: "Durum wheat", 13: "Spring wheat",
    14: "Winter wheat", 21: "Barley", 22: "Durum wheat", 23: "Spring wheat",
    24: "Winter wheat", 26: "Alfalfa", 27: "Other hay", 28: "Oats",
    29: "Millet", 31: "Canola", 32: "Flaxseed", 33: "Safflower",
    34: "Rye", 36: "Alfalfa", 37: "Other hay", 41: "Sugarbeets",
    42: "Dry beans", 43: "Potatoes", 44: "Other crops", 45: "Sugarcane",
    46: "Sweet corn", 47: "Popcorn", 48: "Sweet potatoes", 49: "Misc veg",
    50: "Misc fruit", 51: "Carrots", 53: "Asparagus", 54: "Garlic",
    55: "Cantaloupe", 56: "Cucumbers", 57: "Honeydew", 58: "Lettuce",
    59: "Onions", 60: "Pumpkins", 61: "Fallow/Idle", 63: "Forest",
    64: "Shrubland", 65: "Barren", 66: "Developed", 67: "Water",
    68: "Wetlands", 69: "Nonag/Undefined", 70: "Grass/Pasture",
    71: "Pasture/Grass", 72: "Grass/Pasture", 74: "Woodland",
    75: "Woodland", 76: "Deciduous forest", 77: "Evergreen forest",
    81: "Clouds/No data", 82: "Developed", 83: "Water", 87: "Wetlands",
    88: "Nonag/Undefined", 92: "Aquaculture", 111: "Open water",
    112: "Perennial ice", 121: "Developed open", 122: "Developed low",
    123: "Developed medium", 124: "Developed high", 131: "Barren",
    141: "Deciduous forest", 142: "Evergreen forest", 143: "Mixed forest",
    152: "Shrubland", 176: "Grass/Pasture", 190: "Wetlands",
    195: "Herbaceous wetlands", 255: "Missing",
}


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
class BuildError(RuntimeError):
    """A year cannot be built from the available inputs."""


def iso(d: date) -> str:
    return d.isoformat()


def fmt_day(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]}"


def fmt_range(a: date, b: date) -> str:
    return f"{a.day} {MONTHS[a.month - 1]} - {b.day} {MONTHS[b.month - 1]}"


def month_day(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", value.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"expected MM-DD, got {value!r}")
    return int(m.group(1)), int(m.group(2))


def season_bounds(year: int, start: tuple[int, int], end: tuple[int, int]) -> tuple[date, date]:
    return date(year, *start), date(year, *end)


def in_season(d: date, start: tuple[int, int], end: tuple[int, int]) -> bool:
    key = (d.month, d.day)
    return start <= key <= end


# ---------------------------------------------------------------------------
# runtime root and field discovery
# ---------------------------------------------------------------------------
@dataclass
class FieldPaths:
    field_id: str
    grower: str
    farm: str
    state: str
    field_dir: Path
    boundary: Path
    weather: Path
    tables_dir: Path
    root: Path

    @property
    def satellite_dir(self) -> Path:
        return self.field_dir / "satellite"


def resolve_root(explicit: str | None) -> Path:
    if explicit:
        root = Path(explicit).expanduser()
    else:
        env = os.environ.get("DATA_PIPELINE_DATA_ROOT")
        root = Path(env).expanduser() if env else Path.home() / "my-farm-advisor-runtime"
    if not (root / "data-pipeline").is_dir():
        raise SystemExit(
            f"error: no data-pipeline under {root}\n"
            "       set DATA_PIPELINE_DATA_ROOT or pass --root"
        )
    return root


def locate_field(root: Path, field_id: str) -> FieldPaths:
    growers = root / "data-pipeline" / "growers"
    matches = sorted(growers.glob(f"*/farms/*/fields/{field_id}"))
    if not matches:
        available = sorted(
            p.name for p in growers.glob("*/farms/*/fields/*") if p.is_dir()
        )
        raise SystemExit(
            f"error: field {field_id!r} not found under {growers}\n"
            f"       available: {', '.join(available[:12])}"
            + (" ..." if len(available) > 12 else "")
        )
    if len(matches) > 1:
        raise SystemExit(
            f"error: field id {field_id!r} is ambiguous: "
            + ", ".join(str(m) for m in matches)
        )
    field_dir = matches[0]
    rel = field_dir.relative_to(growers).parts  # grower, farms, farm, fields, id
    grower, farm = rel[0], rel[2]
    return FieldPaths(
        field_id=field_id,
        grower=grower,
        farm=farm,
        state=farm.split("-")[0],
        field_dir=field_dir,
        boundary=field_dir / "boundary" / "field_boundary.geojson",
        weather=field_dir / "weather" / "daily_weather.csv",
        tables_dir=field_dir.parent.parent / "derived" / "tables",
        root=root,
    )


# ---------------------------------------------------------------------------
# boundary
# ---------------------------------------------------------------------------
@dataclass
class Boundary:
    geometry: dict
    centroid: tuple[float, float]
    crs: str


def load_boundary(path: Path) -> Boundary:
    if not path.exists():
        raise BuildError(f"missing field boundary: {path}")
    doc = json.loads(path.read_text())
    if doc.get("type") == "FeatureCollection":
        geoms = [f["geometry"] for f in doc["features"]]
    elif doc.get("type") == "Feature":
        geoms = [doc["geometry"]]
    else:
        geoms = [doc]
    if not geoms:
        raise BuildError(f"boundary has no geometry: {path}")
    geom = geoms[0] if len(geoms) == 1 else {
        "type": "GeometryCollection", "geometries": geoms
    }
    centroid = _centroid(geoms)
    return Boundary(geometry=geom, centroid=centroid, crs="OGC:CRS84")


def _centroid(geoms: Sequence[dict]) -> tuple[float, float]:
    try:  # shapely ships with geopandas, which the pipeline already uses
        from shapely.geometry import shape
        pts = [shape(g).centroid for g in geoms]
        return (float(np.mean([p.x for p in pts])),
                float(np.mean([p.y for p in pts])))
    except Exception:  # pragma: no cover - fallback for a bare venv
        xs, ys = [], []
        for g in geoms:
            _collect_xy(g.get("coordinates", []), xs, ys)
        if not xs:
            return (0.0, 0.0)
        return (float(np.mean(xs)), float(np.mean(ys)))


def _collect_xy(node: Any, xs: list, ys: list) -> None:
    if isinstance(node, (list, tuple)):
        if len(node) >= 2 and all(isinstance(v, (int, float)) for v in node[:2]):
            xs.append(float(node[0]))
            ys.append(float(node[1]))
        else:
            for child in node:
                _collect_xy(child, xs, ys)


# ---------------------------------------------------------------------------
# CDL crop lookup
# ---------------------------------------------------------------------------
@dataclass
class CropInfo:
    name: str
    code: int | None
    share: float | None
    source: str
    detail: str


def crop_name(code: int) -> str:
    return CROP_NAMES.get(code, f"class {code}")


def load_cdl_crop(field: FieldPaths, year: int,
                  centroid: tuple[float, float],
                  geometry: dict) -> tuple[CropInfo, Path | None]:
    """Derived table first, shared CDL raster second.

    Returns the crop and the path of the raster when the answer came from one,
    so the derivation is reproducible and auditable.
    """
    table = _cdl_from_table(field, year)
    if table is not None:
        return table, None
    return _cdl_from_raster(field, year, centroid, geometry)


def _cdl_from_table(field: FieldPaths, year: int) -> CropInfo | None:
    candidates = sorted(field.tables_dir.glob(f"*_{year}_cdl.csv"))
    for path in candidates:
        try:
            with path.open(newline="") as fh:
                rows = [r for r in csv.DictReader(fh)
                        if r.get("field_id") == field.field_id]
        except OSError:
            continue
        if not rows:
            continue
        best = max(rows, key=lambda r: float(r.get("pct") or 0.0))
        code = int(best["crop_code"])
        name = best.get("crop_name") or crop_name(code)
        return CropInfo(
            name=name,
            code=code,
            share=float(best.get("pct") or 0.0),
            source="table",
            detail=str(path),
        )
    return None


def _cdl_from_raster(field: FieldPaths, year: int,
                     centroid: tuple[float, float],
                     geometry: dict) -> tuple[CropInfo, Path | None]:
    """Sample the shared CDL rasters that cover the field centroid.

    The polygon mask pads with class 0 outside the boundary, so shares are
    computed over non-zero pixels only -- otherwise every crop reads ~48%.
    """
    import rasterio
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import transform_geom
    from pyproj import Transformer

    rasters = sorted((field.root / "data-pipeline" / "shared" / "cdl" / "rasters")
                     .glob(f"CDL_{year}_*.tif"))
    for path in rasters:
        try:
            with rasterio.open(path) as src:
                tr = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
                cx, cy = tr.transform(*centroid)
                if not (src.bounds.left <= cx <= src.bounds.right
                        and src.bounds.bottom <= cy <= src.bounds.top):
                    continue
                geom = transform_geom("OGC:CRS84", src.crs, geometry)
                out, _ = rio_mask(src, [geom], crop=True, filled=True, nodata=0)
                arr = out[0]
        except Exception:
            continue
        arr = arr[arr != 0]
        if arr.size == 0:
            continue
        codes, counts = np.unique(arr, return_counts=True)
        order = np.argsort(counts)[::-1]
        code = int(codes[order[0]])
        share = float(100.0 * counts[order[0]] / counts.sum())
        return (
            CropInfo(
                name=crop_name(code),
                code=code,
                share=round(share, 2),
                source="raster",
                detail=str(path),
            ),
            path,
        )
    return CropInfo(name="Unknown", code=None, share=None, source="unknown", detail=""), None


# ---------------------------------------------------------------------------
# weather
# ---------------------------------------------------------------------------
@dataclass
class Day:
    date: date
    t2m: float | None
    tmax: float | None
    tmin: float | None
    precip: float | None
    gdd: float = 0.0
    cum_gdd: float = 0.0
    cum_precip: float = 0.0


REQUIRED_WEATHER = ("T2M_MAX", "T2M_MIN", "PRECTOTCORR")


def load_weather(path: Path) -> list[Day]:
    if not path.exists():
        raise BuildError(f"missing weather file: {path}")
    rows: list[Day] = []
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        missing_cols = [c for c in REQUIRED_WEATHER if c not in (reader.fieldnames or [])]
        if missing_cols:
            raise BuildError(
                f"{path} is missing columns: {', '.join(missing_cols)}"
            )
        for raw in reader:
            try:
                d = date.fromisoformat(raw["date"])
            except (KeyError, ValueError):
                continue
            rows.append(Day(
                date=d,
                t2m=_num(raw.get("T2M")),
                tmax=_num(raw.get("T2M_MAX")),
                tmin=_num(raw.get("T2M_MIN")),
                precip=_num(raw.get("PRECTOTCORR")),
            ))
    rows.sort(key=lambda r: r.date)
    return rows


def _num(value: str | None) -> float | None:
    if value is None:
        return None
    value = value.strip()
    if value in ("", "NA", "NaN", "nan", "-999", "-999.0", "-9999"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def weather_axis(days: Sequence[Day], start: date, end: date,
                 base: float, cap: float) -> tuple[list[Day], dict[str, int]]:
    """Reindex weather onto every day of the season.

    Missing days become explicit None values and are counted, never dropped --
    dropping a day would shift every cumulative value after it.
    """
    by_date = {d.date: d for d in days}
    axis: list[Day] = []
    missing = 0
    day = start
    while day <= end:
        src = by_date.get(day)
        if src is None:
            axis.append(Day(day, None, None, None, None))
            missing += 1
        else:
            axis.append(Day(day, src.t2m, src.tmax, src.tmin, src.precip))
        day += timedelta(days=1)

    cum_gdd = 0.0
    cum_precip = 0.0
    for row in axis:
        if row.tmax is None or row.tmin is None:
            row.gdd = 0.0
        else:
            row.gdd = max(0.0, (min(row.tmax, cap) + max(row.tmin, base)) / 2.0 - base)
        if row.precip is not None:
            cum_precip += row.precip
        cum_gdd += row.gdd
        row.cum_gdd = cum_gdd
        row.cum_precip = cum_precip

    invalid = sum(1 for r in axis if r.tmax is None or r.tmin is None or r.precip is None)
    return axis, {"missing_days": missing, "invalid_days": invalid}


# ---------------------------------------------------------------------------
# satellite scenes
# ---------------------------------------------------------------------------
@dataclass
class Scene:
    date: date
    mean: float
    p10: float
    p90: float
    valid_px: int
    valid_share: float
    contaminated: float | None
    path: Path

    @property
    def band(self) -> float:
        return self.p90 - self.p10


def list_scenes(field: FieldPaths, year: int, sensor: str) -> list[tuple[date, Path]]:
    base = field.satellite_dir / sensor / str(year)
    if not base.is_dir():
        return []
    out: list[tuple[date, Path]] = []
    for child in sorted(base.iterdir()):
        if not child.is_dir():  # skip manifest.json and friends
            continue
        m = re.search(r"_(\d{8})$", child.name)
        if not m:
            continue
        try:
            d = date(int(m.group(1)[:4]), int(m.group(1)[4:6]), int(m.group(1)[6:8]))
        except ValueError:
            continue
        out.append((d, child))
    return out


def read_scene(scene_dir: Path, boundary: Boundary,
               sensor: str) -> Scene | None:
    import rasterio
    from rasterio.mask import mask as rio_mask
    from rasterio.warp import transform_geom

    ndvi_files = sorted(scene_dir.glob("*_ndvi.tif"))
    if not ndvi_files:
        return None
    path = ndvi_files[0]
    inside = None
    with rasterio.open(path) as src:
        geom = transform_geom("OGC:CRS84", src.crs, boundary.geometry)
        try:
            out, _ = rio_mask(src, [geom], crop=False, filled=True, nodata=np.nan)
            arr = np.ma.masked_invalid(out[0])
            from rasterio.features import geometry_mask
            inside = geometry_mask(
                [geom], out_shape=(src.height, src.width),
                transform=src.transform, invert=True,
            )
        except Exception:
            arr = src.read(1, masked=True)
    values = arr.compressed()
    if values.size == 0:
        return None
    inside_px = int(inside.sum()) if inside is not None else int(arr.size)

    contaminated: float | None = None
    scl_files = sorted(scene_dir.glob("*_scl.tif"))
    if scl_files:
        with rasterio.open(scl_files[0]) as scl:
            cls = scl.read(1)
        valid = cls > 0
        total = int(valid.sum())
        if total:
            bad = int(np.isin(cls, (3, 8, 9, 10, 11))[valid].sum())
            contaminated = round(100.0 * bad / total, 2)
    # Landsat carries qa_pixel rather than scl; contamination is reported as
    # unknown instead of a fabricated zero.

    p10, p90 = np.percentile(values, (10, 90))
    return Scene(
        date=_scene_date(scene_dir),
        mean=float(values.mean()),
        p10=float(p10),
        p90=float(p90),
        valid_px=int(values.size),
        valid_share=float(values.size / inside_px) if inside_px else 0.0,
        contaminated=contaminated,
        path=path,
    )


def _scene_date(scene_dir: Path) -> date:
    m = re.search(r"_(\d{8})$", scene_dir.name)
    if not m:
        raise BuildError(f"cannot parse scene date from {scene_dir.name}")
    s = m.group(1)
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


# ---------------------------------------------------------------------------
# events
# ---------------------------------------------------------------------------
@dataclass
class Event:
    date: date
    end: date | None
    type: str
    value: float | None
    unit: str
    panel: int
    severity: str
    note: str
    days: int | None = None
    rate: float | None = None
    start_value: float | None = None
    extra: dict = field(default_factory=dict)


def _runs(flags: Sequence[tuple[date, bool]]) -> list[list[date]]:
    out: list[list[date]] = []
    current: list[date] = []
    for d, flag in flags:
        if flag:
            current.append(d)
        elif current:
            out.append(current)
            current = []
    if current:
        out.append(current)
    return out


def detect_ndvi_events(scenes: Sequence[Scene]) -> dict[str, Event]:
    """Pattern changes in the NDVI series.

    Greening is the steepest positive interval. A fixed NDVI threshold was
    rejected: 2023 crosses 0.20 on 20 Jun and 2021 sits at 0.211 on 26 May on
    bare soil, so a threshold would mislabel both.
    """
    out: dict[str, Event] = {}
    if len(scenes) < 2:
        return out

    rates = []
    for a, b in zip(scenes, scenes[1:]):
        delta = b.mean - a.mean
        span = (b.date - a.date).days or 1
        rates.append((delta / span, delta, a, b, span))

    rise = max(rates, key=lambda r: r[0])
    if rise[0] > 0:
        rate, delta, a, b, span = rise
        out["greening"] = Event(
            date=a.date, end=b.date, type="greening",
            value=b.mean, unit="NDVI", panel=1,
            severity="rapid" if rate >= NDVI_RAPID_RATE else "gradual",
            days=span, rate=round(rate, 4), start_value=a.mean,
            note=f"steepest rise, {span} day bracket",
        )

    peak = max(scenes, key=lambda s: s.mean)
    out["peak"] = Event(
        date=peak.date, end=None, type="ndvi_peak", value=peak.mean,
        unit="NDVI", panel=1, severity="info", note="highest scene mean",
    )

    # Include the peak itself: a decline can begin on the peak scene, and in
    # 2025 the sharpest drop (0.685 -> 0.191 in 32 days) is exactly that
    # interval. Without it the year reports a falling curve and no senescence.
    after_peak = [peak] + [s for s in scenes if s.date > peak.date]
    if len(after_peak) >= 2:
        start = None
        for a, b in zip(after_peak, after_peak[1:]):
            span = (b.date - a.date).days or 1
            if (b.mean - a.mean) / span <= NDVI_SENESCENCE_RATE:
                start = a
                break
        if start is not None:
            last = after_peak[-1]
            span = (last.date - start.date).days or 1
            rate = (last.mean - start.mean) / span
            out["senescence"] = Event(
                date=start.date, end=last.date, type="senescence",
                value=last.mean, unit="NDVI", panel=1,
                severity="severe" if last.mean < NDVI_END_LOW else "moderate",
                days=span, rate=round(rate, 4), start_value=start.mean,
                note="sustained decline after peak",
            )

    if scenes[-1].mean < NDVI_END_LOW:
        out["end_low"] = Event(
            date=scenes[-1].date, end=None, type="ndvi_end_low",
            value=scenes[-1].mean, unit="NDVI", panel=1,
            severity="info", note="final scene below 0.20",
        )

    # dip: an interior scene meaningfully below both neighbours
    for i in range(1, len(scenes) - 1):
        prev, cur, nxt = scenes[i - 1], scenes[i], scenes[i + 1]
        if cur.mean < prev.mean - NDVI_DIP and cur.mean < nxt.mean - NDVI_DIP:
            out["dip"] = Event(
                date=cur.date, end=None, type="ndvi_dip", value=cur.mean,
                unit="NDVI", panel=1, severity="warn",
                note="interior scene below both neighbours",
            )
            break

    # plateau: two or more flat intervals above a closed canopy
    flat: list[Scene] = []
    for a, b in zip(scenes, scenes[1:]):
        span = (b.date - a.date).days or 1
        if abs((b.mean - a.mean) / span) < NDVI_PLATEAU_RATE and min(a.mean, b.mean) >= NDVI_PLATEAU_MIN:
            if not flat:
                flat.append(a)
            flat.append(b)
        elif flat:
            break
    if len(flat) >= 3:
        out["plateau"] = Event(
            date=flat[0].date, end=flat[-1].date, type="ndvi_plateau",
            value=float(np.mean([s.mean for s in flat])), unit="NDVI",
            panel=1, severity="info",
            days=(flat[-1].date - flat[0].date).days,
            note="canopy held flat across scenes",
        )
    return out


def detect_weather_events(axis: Sequence[Day], base: float,
                          heavy_mm: float, hot_c: float, cool_c: float,
                          dry_days: int) -> list[Event]:
    events: list[Event] = []
    dated = [d for d in axis if d.tmax is not None and d.tmin is not None
             and d.precip is not None]

    heavy = [d for d in dated if d.precip >= heavy_mm]
    for d in heavy:
        events.append(Event(
            date=d.date, end=None, type="heavy_rain", value=round(d.precip, 1),
            unit="mm", panel=2, severity="info", note="daily total at or above threshold",
        ))

    for run in _runs([(d.date, d.precip < DRY_MM) for d in dated]):
        if len(run) >= dry_days:
            total = sum(d.precip for d in dated if d.date in set(run))
            events.append(Event(
                date=run[0], end=run[-1], type="dry_spell",
                value=round(total, 1), unit="mm", panel=2,
                severity="severe" if len(run) >= DRY_SEVERE_DAYS else "moderate",
                days=len(run), note="consecutive days below 1 mm",
            ))

    for run in _runs([(d.date, d.tmax >= hot_c) for d in dated]):
        if len(run) >= 2:
            peak = max(d.tmax for d in dated if d.date in set(run))
            events.append(Event(
                date=run[0], end=run[-1], type="heat_spell",
                value=round(peak, 1), unit="degC", panel=3,
                severity="severe" if peak >= hot_c + 3 else "moderate",
                days=len(run), note="consecutive hot days",
            ))

    core = [(d.date, d.tmax) for d in dated
            if (6, 1) <= (d.date.month, d.date.day) <= (8, 31)]
    for run in _runs([(d, t < cool_c) for d, t in core]):
        if len(run) >= COOL_PERIOD_DAYS:
            events.append(Event(
                date=run[0], end=run[-1], type="cool_period",
                value=round(float(np.mean([t for d, t in core if d in set(run)])), 1),
                unit="degC", panel=3, severity="info",
                days=len(run), note="consecutive cool maximums",
            ))

    spring = [d for d in dated if d.tmin <= FROST_C and d.date.month <= 6]
    if spring:
        d = spring[-1]
        events.append(Event(
            date=d.date, end=None, type="frost_spring", value=round(d.tmin, 1),
            unit="degC", panel=3, severity="info", note="last spring minimum at or below 0 C",
        ))
    autumn = [d for d in dated if d.tmin <= FROST_C and d.date.month >= 8]
    if autumn:
        d = autumn[0]
        events.append(Event(
            date=d.date, end=None, type="frost_fall", value=round(d.tmin, 1),
            unit="degC", panel=3, severity="info", note="first autumn minimum at or below 0 C",
        ))

    total_gdd = axis[-1].cum_gdd if axis else 0.0
    if total_gdd > 0:
        for d in axis:
            if d.cum_gdd >= total_gdd / 2.0:
                events.append(Event(
                    date=d.date, end=None, type="half_gdd",
                    value=round(d.cum_gdd, 0), unit="degC-days", panel=4,
                    severity="info", note="half of seasonal GDD accumulated",
                ))
                break

    events.sort(key=lambda e: (e.date, e.type))
    return events


# ---------------------------------------------------------------------------
# markers (numbered, cross-panel)
# ---------------------------------------------------------------------------
MARKER_MIN_GAP_DAYS = 4


def choose_markers(events: Sequence[Event], ndvi: dict[str, Event],
                   axis: Sequence[Day]) -> list[tuple[date, str, int]]:
    """Pick at most six numbered markers, priority ordered, 4-day separation."""
    candidates: list[tuple[int, date, str, int]] = []
    greening = ndvi.get("greening")
    if greening:
        candidates.append((3, greening.date, "green-up starts", 1))
        candidates.append((4, greening.end, "canopy closes", 1))
    if "peak" in ndvi:
        candidates.append((1, ndvi["peak"].date, "NDVI peak", 1))
    if "senescence" in ndvi:
        candidates.append((2, ndvi["senescence"].end, "senescence complete", 1))

    heavy = [e for e in events if e.type == "heavy_rain"]
    if heavy:
        heaviest = max(heavy, key=lambda e: e.value or 0)
        candidates.append((5, heaviest.date, "heaviest rain", 2))
    dry = [e for e in events if e.type == "dry_spell"]
    if dry:
        longest = max(dry, key=lambda e: e.days or 0)
        candidates.append((6, longest.date, "dry spell starts", 2))
    heat = [e for e in events if e.type == "heat_spell"]
    if heat:
        hottest = max(heat, key=lambda e: e.value or 0)
        candidates.append((7, hottest.date, "heat spell", 3))
    half = [e for e in events if e.type == "half_gdd"]
    if half:
        candidates.append((8, half[0].date, "50% GDD", 4))

    chosen: list[tuple[date, str, int]] = []
    for priority, d, label, panel in sorted(candidates):
        if any(abs((d - c[0]).days) < MARKER_MIN_GAP_DAYS for c in chosen):
            continue
        chosen.append((d, label, panel))
        if len(chosen) == 6:
            break
    chosen.sort(key=lambda c: c[0])
    return chosen


# ---------------------------------------------------------------------------
# captions
# ---------------------------------------------------------------------------
BANNED_WORDS = ("dramatic", "excellent", "impressive", "unfortunately",
                "surprisingly", "clearly", "amazing", "perfect")


def build_captions(scenes: Sequence[Scene], ndvi: dict[str, Event],
                   events: Sequence[Event], metrics: dict) -> list[str]:
    caps: list[str] = []
    max_ndvi = max((s.mean for s in scenes), default=0.0)

    g = ndvi.get("greening")
    if g:
        lead = (f"Panel 1 - greening bracketed {fmt_range(g.date, g.end)}: "
                f"NDVI {g.start_value:.2f} to {g.value:.2f} ({g.rate:+.3f}/day)")
        before = [s for s in scenes if s.date < g.date]
        gap = (g.date - before[-1].date).days if before else 0
        if gap > GAP_NOTE_DAYS:
            lead += f"; no scene for the {gap} days before {fmt_day(g.date)}."
        else:
            lead += "."
        caps.append(lead)

    peak = ndvi.get("peak")
    sen = ndvi.get("senescence")
    if peak:
        total = metrics["weather"]["gdd_total"] or 1.0
        at_peak = metrics["scene_gdd_at_peak"]
        text = (f"Panel 1 - peak {peak.value:.3f} on {fmt_day(peak.date)} "
                f"({100.0 * at_peak / total:.0f}% of seasonal GDD)")
        if sen:
            text += (f", then {sen.value:.3f} by {fmt_day(sen.end)} "
                     f"({sen.rate:+.3f}/day).")
        else:
            text += "."
        caps.append(text)

    heat = [e for e in events if e.type == "heat_spell"]
    if heat:
        h = max(heat, key=lambda e: e.value or 0)
        hot_days = metrics["weather"]["hot_days"]
        if h.end and h.end != h.date:
            caps.append(
                f"Panel 3 - hottest spell {fmt_range(h.date, h.end)} peaking "
                f"{h.value:.1f} C; {hot_days} days at or above 35 C in season."
            )
        else:
            caps.append(
                f"Panel 3 - hottest day {fmt_day(h.date)} at {h.value:.1f} C; "
                f"{hot_days} days at or above 35 C in season."
            )

    if not heat and len(caps) < 5:
        stretch = metrics["weather"]["coolest_stretch"]
        caps.append(
            f"Panel 3 - coolest 3-day stretch {stretch['mean']:.1f} C mean max "
            f"from {fmt_day(date.fromisoformat(stretch['start']))}; no 3-day run "
            f"below {COOL_C:.0f} C and no 2-day spell at {HOT_C:.0f} C."
        )

    half = [e for e in events if e.type == "half_gdd"]
    if half:
        caps.append(
            f"Panel 4 - half of {metrics['weather']['gdd_total']:,.0f} C-days "
            f"reached {fmt_day(half[0].date)}; {metrics['scene_gdd_at_peak']:,.0f} "
            f"C-days had accumulated by the {fmt_day(peak.date) if peak else 'peak'} scene."
        )

    heavy = [e for e in events if e.type == "heavy_rain"]
    if heavy:
        h = max(heavy, key=lambda e: e.value or 0)
        phase = ""
        if sen and h.date > sen.date:
            phase = f", after NDVI had fallen to {sen.value:.2f}"
        caps.append(
            f"Panel 2 - heaviest rain {h.value:.1f} mm on {fmt_day(h.date)}{phase}; "
            f"{metrics['weather']['precip_total']:.0f} mm season total across "
            f"{len(heavy)} heavy days."
        )

    dry = [e for e in events if e.type == "dry_spell"]
    if len(caps) < 5 and dry:
        d = max(dry, key=lambda e: e.days or 0)
        caps.append(
            f"Panel 2 - {d.days}-day dry spell {fmt_range(d.date, d.end)} "
            f"totalling {d.value:.1f} mm."
        )

    return caps[:5]


def check_captions(captions: Sequence[str]) -> None:
    if not (3 <= len(captions) <= 5):
        raise BuildError(f"expected 3-5 captions, got {len(captions)}")
    if sum(len(c) for c in captions) > 800:
        raise BuildError("caption block exceeds 800 characters")
    for cap in captions:
        if not re.search(r"Panel [1-4]", cap):
            raise BuildError(f"caption missing panel reference: {cap!r}")
        if not re.search(r"\d", cap):
            raise BuildError(f"caption missing a number: {cap!r}")
        if not re.search(r"\b\d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", cap):
            raise BuildError(f"caption missing a date: {cap!r}")
        if len(cap) > 140:
            raise BuildError(f"caption longer than 140 characters: {cap!r}")
        lowered = cap.lower()
        for word in BANNED_WORDS:
            if word in lowered:
                raise BuildError(f"caption uses subjective wording {word!r}: {cap!r}")


# ---------------------------------------------------------------------------
# dashboard
# ---------------------------------------------------------------------------
COL = {
    "ndvi": "#2e7d32", "ndvi_band": "#dcefdc",
    "precip": "#6ba3cf", "cum": "#c62828",
    "tmax": "#c62828", "tmin": "#1565c0", "range": "#fbe3cf",
    "gdd": "#6a1b9a", "gdd_fill": "#eee2f5",
    "heat": "#f6dede", "dry": "#efefef", "frost": "#e9eef5",
    "event": "#777777", "grid": "#e2e2e2", "text": "#222222",
    "muted": "#666666",
}


def _style() -> None:
    import matplotlib as mpl
    mpl.use("Agg")
    mpl.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": "#999999",
        "axes.linewidth": 0.7,
        "xtick.color": "#333333",
        "ytick.color": "#333333",
        "axes.grid": True,
        "grid.color": COL["grid"],
        "grid.linewidth": 0.55,
        "grid.linestyle": "-",
        "axes.axisbelow": True,
    })


def render_dashboard(path: Path, *, field_id: str, year: int, crop: CropInfo,
                     scenes: Sequence[Scene], axis: Sequence[Day],
                     events: Sequence[Event], ndvi: dict[str, Event],
                     markers: Sequence[tuple[date, str, int]],
                     captions: Sequence[str], metrics: dict) -> dict:
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib.ticker import FixedLocator

    _style()
    fig, axes = plt.subplots(
        4, 1, figsize=(13, 15.5), sharex=True,
        gridspec_kw={"height_ratios": [1.15, 1, 1, 1]},
    )
    fig.subplots_adjust(left=0.078, right=0.925, top=0.945,
                        bottom=0.10, hspace=0.24)

    start, end = axis[0].date, axis[-1].date
    dates = [d.date for d in axis]
    tmax = np.array([d.tmax if d.tmax is not None else np.nan for d in axis])
    tmin = np.array([d.tmin if d.tmin is not None else np.nan for d in axis])
    precip = np.array([d.precip if d.precip is not None else np.nan for d in axis])
    cum_precip = np.array([d.cum_precip for d in axis])
    cum_gdd = np.array([d.cum_gdd for d in axis])

    crop_label = crop.name
    if crop.share is not None:
        crop_label += f" (CDL {crop.share:.1f}%)"
    if crop.source == "raster":
        crop_label += " [CDL raster]"

    fig.suptitle(f"{field_id} - {year} - {crop_label}",
                 fontsize=13, fontweight="bold", y=0.985)
    fig.text(0.5, 0.960,
             f"Apr 1 - Oct 31 - {len(scenes)} satellite scenes - "
             f"{len(axis)} weather days",
             ha="center", fontsize=9, color="#444444")

    # --- 01 NDVI ----------------------------------------------------------
    ax = axes[0]
    for a, b in zip(scenes, scenes[1:]):
        if (b.date - a.date).days > GAP_NOTE_DAYS:
            ax.axvspan(a.date, b.date, color="#f7f7f7", zorder=0, lw=0)
    sx = [s.date for s in scenes]
    sm = [s.mean for s in scenes]
    ax.fill_between(sx, [s.p10 for s in scenes], [s.p90 for s in scenes],
                    color=COL["ndvi_band"], lw=0, zorder=1,
                    label="p10-p90 of field pixels")
    ax.plot(sx, sm, "-o", color=COL["ndvi"], lw=1.6, ms=5, zorder=3,
            label="field mean NDVI")
    ax.axhline(0.30, ls=":", lw=0.9, color="#999999", zorder=2)
    ax.text(start, 0.315, "canopy closure 0.30", fontsize=6.5, color=COL["muted"])
    peak = ndvi.get("peak")
    if peak:
        ax.annotate(f"{peak.value:.3f}", xy=(peak.date, peak.value),
                    xytext=(6, 6), textcoords="offset points",
                    fontsize=7, color=COL["ndvi"], fontweight="bold")
    g = ndvi.get("greening")
    if g and g.end:
        ax.annotate("", xy=(g.end, 0.06), xytext=(g.date, 0.06),
                    arrowprops=dict(arrowstyle="<->", color=COL["muted"],
                                    lw=0.8, shrinkA=0, shrinkB=0))
    # one rotated label for the largest gap
    biggest = None
    for a, b in zip(scenes, scenes[1:]):
        span = (b.date - a.date).days
        if span > GAP_NOTE_DAYS and (biggest is None or span > biggest[0]):
            biggest = (span, a.date, b.date)
    if biggest:
        mid = biggest[1] + (biggest[2] - biggest[1]) / 2
        ax.text(mid, 0.80, f"no scene\n{biggest[0]} d", rotation=90,
                ha="center", va="center", fontsize=6.2, color="#999999")
    ax.set_ylabel("NDVI (unitless)")
    ax.set_ylim(0, 1.18)
    ax.yaxis.set_major_locator(FixedLocator([0, 0.2, 0.4, 0.6, 0.8, 1.0]))
    ax.set_title("01  NDVI - Sentinel-2, field mean", loc="left",
                 fontweight="bold", pad=6)
    ax.legend(loc="center left", fontsize=7, frameon=False, ncol=2)

    # --- 02 precipitation -------------------------------------------------
    ax = axes[1]
    top = max(45.0, float(np.nanmax(precip)) * 1.25)
    ax.set_ylim(0, top)
    dry = [e for e in events if e.type == "dry_spell"]
    for e in dry:
        ax.axvspan(e.date, e.end, color=COL["dry"], zorder=0, lw=0)
        mid = e.date + (e.end - e.date) / 2
        ax.text(mid, top * 0.90, "dry", ha="center", va="top",
                fontsize=6, color="#999999")
    ax.bar(dates, precip, width=1.0, color=COL["precip"], lw=0, zorder=2,
           label="daily precipitation")
    ax.axhline(HEAVY_RAIN_MM, ls="--", lw=0.8, color="#9bb7cd", zorder=2)
    ax.text(start, HEAVY_RAIN_MM + 1.6, "25 mm heavy rain", fontsize=6.5,
            color="#6b8296",
            bbox=dict(fc="white", ec="none", pad=1.0))
    ax.set_ylabel("mm day$^{-1}$")
    ax2 = ax.twinx()
    ax2.plot(dates, cum_precip, color=COL["cum"], lw=1.5, zorder=4,
             label="cumulative")
    ax2.set_ylabel("cumulative mm", color=COL["cum"])
    ax2.tick_params(axis="y", colors=COL["cum"], labelsize=7)
    ax2.spines["right"].set_color(COL["cum"])
    ax2.set_ylim(0, max(1.0, float(np.nanmax(cum_precip)) * 1.18))
    ax.set_title("02  Precipitation", loc="left", fontweight="bold", pad=6)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COL["precip"], lw=0),
               plt.Line2D([], [], color=COL["cum"], lw=1.5)]
    ax.legend(handles, ["daily (left)", "cumulative (right)"],
              loc="upper left", fontsize=7, frameon=False, ncol=2)

    # --- 03 temperature ---------------------------------------------------
    ax = axes[2]
    heat = [e for e in events if e.type == "heat_spell"]
    for e in heat:
        ax.axvspan(e.date, e.end, color=COL["heat"], zorder=0, lw=0)
    for e in events:
        if e.type in ("frost_spring", "frost_fall"):
            ax.axvspan(e.date - timedelta(days=1), e.date + timedelta(days=1),
                       color=COL["frost"], zorder=0, lw=0)
    ax.fill_between(dates, tmin, tmax, color=COL["range"], lw=0, zorder=1,
                    label="daily range")
    ax.plot(dates, tmax, color=COL["tmax"], lw=1.0, zorder=3, label="Tmax")
    ax.plot(dates, tmin, color=COL["tmin"], lw=1.0, zorder=3, label="Tmin")
    ax.axhline(HOT_C, ls="--", lw=0.9, color="#b71c1c", zorder=2)
    ax.text(start, HOT_C + 0.9, "35 C hot", fontsize=6.5, color="#b71c1c",
            bbox=dict(fc="white", ec="none", pad=1.0))
    ax.axhline(0, ls="--", lw=0.9, color="#0d47a1", zorder=2)
    ax.text(start, -4.2, "0 C frost", fontsize=6.5, color="#0d47a1",
            bbox=dict(fc="white", ec="none", pad=1.0))
    ax.set_ylabel("$^{\\circ}$C")
    ax.set_ylim(-7, 45)
    ax.set_title("03  Temperature & extremes", loc="left",
                 fontweight="bold", pad=6)
    ax.legend(loc="upper left", fontsize=7, frameon=False, ncol=3)

    # --- 04 cumulative GDD ------------------------------------------------
    ax = axes[3]
    ax.fill_between(dates, 0, cum_gdd, color=COL["gdd_fill"], lw=0, zorder=1)
    ax.plot(dates, cum_gdd, color=COL["gdd"], lw=1.8, zorder=3,
            label="cumulative GDD")
    ax.plot([s.date for s in scenes],
            [metrics["scene_gdd"].get(iso(s.date), np.nan) for s in scenes],
            "o", color=COL["gdd"], ms=3.5, zorder=4, label="scene dates")
    total = cum_gdd[-1]
    ax.axhline(total / 2, ls=":", lw=0.9, color="#999999", zorder=2)
    half = [e for e in events if e.type == "half_gdd"]
    if half:
        ax.text(start, total / 2 + total * 0.025,
                f"50% = {total / 2:,.0f} C-days on {fmt_day(half[0].date)}",
                fontsize=6.8, color=COL["muted"],
                bbox=dict(fc="white", ec="none", pad=1.2))
    ax.set_ylabel("$^{\\circ}$C-days")
    ax.set_ylim(0, total * 1.15)
    ax.set_title(f"04  Cumulative GDD (base {GDD_BASE_C:.0f} C, cap {GDD_CAP_C:.0f} C)",
                 loc="left", fontweight="bold", pad=6)
    ax.legend(loc="upper left", fontsize=7, frameon=False, ncol=2)

    # --- shared axis, markers, captions -----------------------------------
    for ax in axes:
        ax.set_xlim(start, end)
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax.tick_params(axis="x", labelsize=7, colors="#555555",
                       labelbottom=True)
    axes[-1].set_xlabel(f"{year} growing season")

    for i, (md, label, panel) in enumerate(markers):
        for ax in axes:
            ax.axvline(md, color=COL["event"], lw=0.7,
                       ls=(0, (3, 3)), zorder=5)
        row = 1.10 if i % 2 == 0 else 1.01
        axes[0].text(md, row, str(i + 1), ha="center", va="center",
                     fontsize=8, fontweight="bold", zorder=6,
                     bbox=dict(boxstyle="circle,pad=0.18", fc="white",
                               ec="#555555", lw=0.6))

    fig.text(0.012, 0.008, "\n".join(
        f"{i + 1}. {cap}" for i, cap in enumerate(captions)),
        fontsize=7.4, va="bottom", ha="left", linespacing=1.5,
        color=COL["text"])

    return _save_budgeted(fig, path)


def _save_budgeted(fig, path: Path) -> dict:
    from PIL import Image

    ladder = [(110, 256), (110, 192), (100, 256), (100, 192), (100, 128)]
    last = 0
    for dpi, colours in ladder:
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, facecolor="white")
        buf.seek(0)
        image = Image.open(buf).convert("RGB")
        quant = image.quantize(colors=colours, method=Image.Quantize.MEDIANCUT,
                               dither=Image.Dither.NONE)
        out = io.BytesIO()
        quant.save(out, format="PNG", optimize=True)
        size = out.tell()
        last = size
        if size <= MAX_IMAGE_BYTES:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(out.getvalue())
            return {"path": str(path), "bytes": size, "dpi": dpi,
                    "colours": colours, "width": image.width,
                    "height": image.height}
    raise BuildError(f"dashboard still {last} bytes after the size ladder")


# ---------------------------------------------------------------------------
# metrics and outputs
# ---------------------------------------------------------------------------
def summarise(*, field: FieldPaths, year: int, crop: CropInfo,
              scenes: Sequence[Scene], axis: Sequence[Day],
              events: Sequence[Event], ndvi: dict[str, Event],
              quality: dict) -> dict:
    dated = [d for d in axis if d.tmax is not None and d.precip is not None]
    hot_days = sum(1 for d in dated if d.tmax >= HOT_C)
    warm_days = sum(1 for d in dated if d.tmax >= WARM_C)
    frost_days = sum(1 for d in dated if d.tmin is not None and d.tmin <= FROST_C)
    heavy_days = sum(1 for d in dated if d.precip >= HEAVY_RAIN_MM)
    dry_runs = [e for e in events if e.type == "dry_spell"]
    peak = ndvi.get("peak")

    core = [(d.date, d.tmax) for d in dated
            if (6, 1) <= (d.date.month, d.date.day) <= (8, 31)]
    coolest = {"mean": None, "start": None, "end": None}
    for i in range(len(core) - 2):
        window = core[i:i + 3]
        mean = float(np.mean([t for _, t in window]))
        if coolest["mean"] is None or mean < coolest["mean"]:
            coolest = {"mean": round(mean, 1), "start": iso(window[0][0]),
                       "end": iso(window[2][0])}

    scene_gdd = {}
    by_date = {d.date: d for d in axis}
    for s in scenes:
        row = by_date.get(s.date)
        scene_gdd[iso(s.date)] = round(row.cum_gdd, 1) if row else None

    gaps = []
    for a, b in zip(scenes, scenes[1:]):
        span = (b.date - a.date).days
        gaps.append({"start": iso(a.date), "end": iso(b.date), "days": span})

    return {
        "skill": SKILL_NAME,
        "version": SKILL_VERSION,
        "field": field.field_id,
        "grower": field.grower,
        "farm": field.farm,
        "year": year,
        "crop": {"name": crop.name, "code": crop.code,
                 "share": crop.share, "source": crop.source,
                 "detail": crop.detail},
        "season": {"start": iso(axis[0].date), "end": iso(axis[-1].date),
                   "days": len(axis)},
        "scenes": [
            {"date": iso(s.date), "mean": round(s.mean, 4),
             "p10": round(s.p10, 4), "p90": round(s.p90, 4),
             "valid_px": s.valid_px,
             "valid_share": round(100 * s.valid_share, 2),
             "contaminated_pct": s.contaminated}
            for s in scenes
        ],
        "gaps": gaps,
        "scene_gdd": scene_gdd,
        "scene_gdd_at_peak": (
            scene_gdd.get(iso(peak.date), 0.0) if peak else 0.0
        ),
        "weather": {
            "gdd_total": round(axis[-1].cum_gdd, 1),
            "precip_total": round(axis[-1].cum_precip, 1),
            "heavy_days": heavy_days,
            "hot_days": hot_days,
            "warm_days": warm_days,
            "frost_days": frost_days,
            "dry_spell_max": max((e.days or 0 for e in dry_runs), default=0),
            "coolest_stretch": coolest,
            "gdd_base_c": GDD_BASE_C,
            "gdd_cap_c": GDD_CAP_C,
        },
        "events": {
            "count": len(events),
            "by_type": _count_by_type(events),
        },
        "quality": quality,
        "generated_at": _now(),
    }


def _count_by_type(events: Iterable[Event]) -> dict[str, int]:
    out: dict[str, int] = {}
    for e in events:
        out[e.type] = out.get(e.type, 0) + 1
    return dict(sorted(out.items()))


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_events(path: Path, year: int, events: Sequence[Event]) -> None:
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["year", "date", "end_date", "type", "value", "unit",
                         "panel", "severity", "days", "rate_per_day", "note"])
        for e in events:
            writer.writerow([
                year, iso(e.date), iso(e.end) if e.end else "",
                e.type,
                "" if e.value is None else f"{e.value:g}",
                e.unit, e.panel, e.severity,
                "" if e.days is None else e.days,
                "" if e.rate is None else f"{e.rate:g}",
                e.note,
            ])


def write_crop_table(path: Path, field_id: str, year: int, crop: CropInfo) -> None:
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["field_id", "year", "crop_code", "crop_name",
                         "pct", "crop_source", "source_file"])
        writer.writerow([field_id, year, crop.code, crop.name,
                         "" if crop.share is None else f"{crop.share:.2f}",
                         crop.source, crop.detail])


# ---------------------------------------------------------------------------
# validation / input audit
# ---------------------------------------------------------------------------
@dataclass
class Audit:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    info: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def result(self) -> str:
        if self.errors:
            return "FAIL"
        return "PASS" if not self.warnings else "PASS (with warnings)"


def audit_field_year(field: FieldPaths, year: int, *, sensor: str,
                     start_md: tuple[int, int], end_md: tuple[int, int]
                     ) -> tuple[Audit, list[Scene], CropInfo, list[Day], list[Day]]:
    audit = Audit()
    start, end = season_bounds(year, start_md, end_md)

    if not field.boundary.exists():
        audit.errors.append(f"missing boundary {field.boundary}")
        boundary = Boundary({"type": "Polygon", "coordinates": []}, (0.0, 0.0), "OGC:CRS84")
    else:
        boundary = load_boundary(field.boundary)
    audit.info["centroid"] = boundary.centroid

    crop, crop_path = CropInfo("Unknown", None, None, "unknown", ""), None
    try:
        crop, crop_path = load_cdl_crop(field, year, boundary.centroid,
                                        boundary.geometry)
    except Exception as exc:  # raster fallback can fail for many reasons
        audit.warnings.append(f"CDL lookup failed: {exc}")
    if crop.source == "unknown":
        audit.errors.append(f"no CDL crop for {field.field_id} {year}")
    elif crop.share is not None and crop.share < 60:
        audit.warnings.append(
            f"dominant CDL crop only {crop.share:.1f}% of field pixels"
        )

    try:
        weather = load_weather(field.weather)
    except BuildError as exc:
        audit.errors.append(str(exc))
        weather = []
    axis, missing = weather_axis(weather, start, end, GDD_BASE_C, GDD_CAP_C)
    if not weather:
        pass
    elif missing["missing_days"]:
        audit.warnings.append(
            f"{missing['missing_days']} weather days absent from the season axis"
        )
        if missing["missing_days"] > 0.05 * len(axis):
            audit.errors.append("more than 5% of season weather days missing")
    if missing["invalid_days"]:
        audit.warnings.append(
            f"{missing['invalid_days']} days with incomplete values"
        )
    for col in ("T2M_MAX", "T2M_MIN", "PRECTOTCORR"):
        if weather and all(getattr(row, {"T2M_MAX": "tmax", "T2M_MIN": "tmin",
                                        "PRECTOTCORR": "precip"}[col]) is None
                           for row in weather):
            audit.errors.append(f"column {col} is entirely empty")

    raw = list_scenes(field, year, sensor)
    audit.info["scenes_on_disk"] = len(raw)
    in_window = [(d, p) for d, p in raw if in_season(d, start_md, end_md)]
    audit.info["scenes_in_season"] = len(in_window)
    audit.info["excluded"] = [iso(d) for d, _ in raw
                              if not in_season(d, start_md, end_md)]

    if not raw:
        audit.errors.append(
            f"no {sensor} scenes for {field.field_id} {year}"
        )

    scenes: list[Scene] = []
    for d, scene_dir in in_window:
        try:
            scene = read_scene(scene_dir, boundary, sensor)
        except Exception as exc:
            audit.warnings.append(f"cannot read {scene_dir.name}: {exc}")
            continue
        if scene is None:
            audit.warnings.append(f"{scene_dir.name}: no valid pixels, dropped")
            continue
        scenes.append(scene)
    scenes.sort(key=lambda s: s.date)

    if scenes and len(scenes) < MIN_SCENES:
        audit.errors.append(
            f"only {len(scenes)} usable scenes; need at least {MIN_SCENES}"
        )
    if scenes:
        spans = [(b.date - a.date).days for a, b in zip(scenes, scenes[1:])]
        if spans and max(spans) > GAP_NOTE_DAYS:
            audit.notes.append(
                f"largest scene gap {max(spans)} days "
                f"({iso(scenes[spans.index(max(spans))].date)} to "
                f"{iso(scenes[spans.index(max(spans)) + 1].date)})"
            )
        for s in scenes:
            if s.valid_share < 0.8:
                audit.warnings.append(
                    f"{iso(s.date)}: only {100 * s.valid_share:.1f}% valid pixels"
                )
            if s.contaminated is not None and s.contaminated > 5:
                audit.warnings.append(
                    f"{iso(s.date)}: {s.contaminated:.1f}% cloud/shadow/snow"
                )

    weather_dates = {d.date for d in axis}
    for s in scenes:
        if s.date not in weather_dates:
            audit.errors.append(f"scene {iso(s.date)} has no weather day")

    return audit, scenes, crop, axis, raw


def print_audit(field: FieldPaths, year: int, audit: Audit,
                scenes: Sequence[Scene], crop: CropInfo, axis: Sequence[Day],
                sensor: str) -> None:
    info = audit.info
    cx, cy = info.get("centroid", (float("nan"), float("nan")))
    print(f"{SKILL_NAME} {SKILL_VERSION} - input audit")
    print()
    print(f"[1] field")
    print(f"    id        {field.field_id}   grower {field.grower}   farm {field.farm}")
    print(f"    dir       {field.field_dir}")
    print(f"    boundary  {field.boundary.name}   centroid {cx:.5f}, {cy:.5f}")
    print()
    print(f"[2] crop-year")
    print(f"    crop      {crop.name} (code {crop.code})"
          + (f"   dominant {crop.share:.2f}%" if crop.share is not None else ""))
    print(f"    source    {crop.source}")
    print(f"    detail    {crop.detail}")
    print()
    print(f"[3] NDVI inventory ({sensor})")
    print(f"    on disk   {info.get('scenes_on_disk', 0)}")
    print(f"    in season {len(scenes)}")
    if scenes:
        print(f"    dates     " + " ".join(iso(s.date) for s in scenes))
        print(f"    valid px  " + ", ".join(str(s.valid_px) for s in scenes))
        if info.get("excluded"):
            print(f"    excluded  " + ", ".join(info["excluded"]))
    print()
    print(f"[4] weather")
    print(f"    file      {field.weather}")
    print(f"    season    {len(axis)} days   "
          f"missing {axis_missing(axis)}")
    print(f"    totals    GDD {axis[-1].cum_gdd:,.0f} C-days   "
          f"precip {axis[-1].cum_precip:,.0f} mm")
    print()
    print(f"[5] alignment")
    print(f"    axis      {iso(axis[0].date)} .. {iso(axis[-1].date)} "
          f"({len(axis)} days)")
    print()
    for note in audit.notes:
        print(f"    note: {note}")
    for warning in audit.warnings:
        print(f"    WARN: {warning}")
    for error in audit.errors:
        print(f"    FAIL: {error}")
    print()
    print(f"RESULT: {audit.result()}   ({len(audit.errors)} errors, "
          f"{len(audit.warnings)} warnings)")


def axis_missing(axis: Sequence[Day]) -> int:
    return sum(1 for d in axis if d.tmax is None or d.tmin is None or d.precip is None)


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------
def build_year(field: FieldPaths, year: int, out_root: Path, *,
               sensor: str, start_md: tuple[int, int],
               end_md: tuple[int, int]) -> dict:
    audit, scenes, crop, axis, raw = audit_field_year(
        field, year, sensor=sensor, start_md=start_md, end_md=end_md
    )
    if not audit.ok:
        raise BuildError("; ".join(audit.errors) or "input audit failed")
    if len(scenes) < MIN_SCENES:
        raise BuildError(f"only {len(scenes)} usable scenes")

    ndvi = detect_ndvi_events(scenes)
    events = detect_weather_events(
        axis, GDD_BASE_C, HEAVY_RAIN_MM, HOT_C, COOL_C, DRY_SPELL_DAYS
    )
    metrics = summarise(field=field, year=year, crop=crop, scenes=scenes,
                        axis=axis, events=events, ndvi=ndvi,
                        quality={"warnings": audit.warnings,
                                 "notes": audit.notes,
                                 "excluded_scenes": audit.info.get("excluded", [])})
    markers = choose_markers(events, ndvi, axis)
    captions = build_captions(scenes, ndvi, events, metrics)
    check_captions(captions)

    year_dir = out_root / field.field_id / str(year)
    year_dir.mkdir(parents=True, exist_ok=True)
    image = render_dashboard(
        year_dir / "dashboard.png", field_id=field.field_id, year=year,
        crop=crop, scenes=scenes, axis=axis, events=events, ndvi=ndvi,
        markers=markers, captions=captions, metrics=metrics,
    )
    metrics["image"] = image
    metrics["captions"] = captions
    metrics["markers"] = [{"date": iso(d), "label": label, "panel": panel}
                          for d, label, panel in markers]

    write_events(year_dir / "events.csv", year, events)
    if crop.source == "raster":
        write_crop_table(year_dir / f"cdl_{field.field_id}_{year}.csv",
                         field.field_id, year, crop)
    (year_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2) + "\n"
    )
    return metrics


def years_for_field(field: FieldPaths, sensor: str) -> list[int]:
    base = field.satellite_dir / sensor
    if not base.is_dir():
        return []
    out = []
    for child in base.iterdir():
        if child.is_dir() and re.fullmatch(r"\d{4}", child.name):
            out.append(int(child.name))
    return sorted(out)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog=SKILL_NAME,
        description="Aligned NDVI/weather dashboard for one field-year.",
    )
    p.add_argument("--field", required=True, help="field id, e.g. ia-r3")
    p.add_argument("--year", type=int, action="append",
                   help="year to build (repeatable)")
    p.add_argument("--all-years", action="store_true",
                   help="build every year with satellite data")
    p.add_argument("--check-inputs", action="store_true",
                   help="audit inputs and exit without plotting")
    p.add_argument("--sensor", default="sentinel",
                   choices=("sentinel", "landsat"))
    p.add_argument("--season-start", type=month_day, default=(4, 1),
                   metavar="MM-DD")
    p.add_argument("--season-end", type=month_day, default=(10, 31),
                   metavar="MM-DD")
    p.add_argument("--gdd-base", type=float, default=GDD_BASE_C)
    p.add_argument("--gdd-cap", type=float, default=GDD_CAP_C)
    p.add_argument("--heavy-rain-mm", type=float, default=HEAVY_RAIN_MM)
    p.add_argument("--hot-c", type=float, default=HOT_C)
    p.add_argument("--cool-c", type=float, default=COOL_C)
    p.add_argument("--dry-spell-days", type=int, default=DRY_SPELL_DAYS)
    p.add_argument("--out", default=None,
                   help="output root (default: derived/eda/field-season-storyline)")
    p.add_argument("--root", default=None,
                   help="runtime root (default: $DATA_PIPELINE_DATA_ROOT)")
    p.add_argument("--clean", action="store_true",
                   help="remove this field's output directory first")
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    global GDD_BASE_C, GDD_CAP_C, HEAVY_RAIN_MM, HOT_C, COOL_C, DRY_SPELL_DAYS
    GDD_BASE_C = args.gdd_base
    GDD_CAP_C = args.gdd_cap
    HEAVY_RAIN_MM = args.heavy_rain_mm
    HOT_C = args.hot_c
    COOL_C = args.cool_c
    DRY_SPELL_DAYS = args.dry_spell_days

    root = resolve_root(args.root)
    field = locate_field(root, args.field)
    out_root = (Path(args.out).expanduser() if args.out
                else root / "data-pipeline" / "derived" / "eda" / SKILL_NAME)

    if args.all_years and args.year:
        raise SystemExit("error: use --year or --all-years, not both")
    years = args.year or []
    if args.all_years:
        years = years_for_field(field, args.sensor)
        if not years:
            raise SystemExit(
                f"error: no {args.sensor} years for {field.field_id}"
            )
    if not years and not args.check_inputs:
        raise SystemExit("error: pass --year, --all-years, or --check-inputs")

    if args.clean:
        target = out_root / field.field_id
        if target.exists():
            import shutil
            shutil.rmtree(target)

    exit_code = 0
    for year in years:
        audit, scenes, crop, axis, raw = audit_field_year(
            field, year, sensor=args.sensor,
            start_md=args.season_start, end_md=args.season_end,
        )
        if args.check_inputs:
            print_audit(field, year, audit, scenes, crop, axis, args.sensor)
            print()
        if not audit.ok:
            exit_code = 1
            if args.check_inputs:
                continue
            print(f"{year}: FAIL - " + "; ".join(audit.errors), file=sys.stderr)
            continue
        if args.check_inputs:
            continue
        try:
            metrics = build_year(
                field, year, out_root, sensor=args.sensor,
                start_md=args.season_start, end_md=args.season_end,
            )
        except BuildError as exc:
            print(f"{year}: FAIL - {exc}", file=sys.stderr)
            exit_code = 2
            continue
        if not args.quiet:
            img = metrics["image"]
            print(f"{year}: {crop.name} - {len(scenes)} scenes - "
                  f"{img['bytes'] / 1024:.1f} KB - {img['path']}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
