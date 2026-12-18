"""Plotly figure builders and analytical summaries for the dashboard."""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

PLOT_FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
INK = "#1e2d23"
MUTED = "#5f7064"
GRID = "#e8eee7"
LINE = "#d7e0d6"
GREEN = "#27523b"
GREEN_DEEP = "#1b3829"

GROWER_COLOR_MAP = {
    "ia-grower-01": "#2f6b4f",
    "il-grower-01": "#2c6e8f",
    "ne-grower-01": "#b8792c",
}
GROWER_FALLBACK_COLORS = ["#2f6b4f", "#2c6e8f", "#b8792c", "#7b5b8f", "#8d5a4b"]
SOIL_COMPONENT_COLORS = {
    "om": "#264f38",
    "ph": "#5f8f67",
    "cec": "#2c6e8f",
    "awc": "#80abc3",
    "drainage": "#c58b2b",
}
SOIL_UNITS = {
    "om": ("soil_om_pct", "% organic matter", 1),
    "ph": ("soil_ph", "pH", 2),
    "cec": ("soil_cec", "meq/100 g CEC", 1),
    "awc": ("soil_awc_in", "in available water capacity", 1),
    "drainage": ("drainage_class", "", 0),
}
MAP_METRICS: dict[str, dict[str, Any]] = {
    "soil_health_score": {
        "label": "Soil Health Score",
        "colorbar": "Score (0–100)",
        "colorscale": [
            [0.0, "#b94e3b"],
            [0.35, "#e2ad60"],
            [0.65, "#9fc38e"],
            [1.0, "#1f5a3d"],
        ],
        "digits": 1,
        "suffix": "",
        "story": "Lower scores flag fields where organic matter, pH, CEC, water capacity or drainage are limiting.",
    },
    "crop_diversity": {
        "label": "Rotation diversity",
        "colorbar": "Distinct crops",
        "colorscale": [[0.0, "#c78a32"], [1.0, "#2f6b4f"]],
        "digits": 0,
        "suffix": " crops",
        "fixed_range": (1.0, 2.0),
        "colorbar_ticks": ([1, 2], ["1 crop (continuous corn)", "2 crops (rotation)"]),
        "story": "Continuous corn is a diversification opportunity, not automatically a poor result.",
    },
    "avg_precip_mm": {
        "label": "Growing-season precipitation",
        "colorbar": "5-yr mean (mm)",
        "colorscale": [[0.0, "#e8c07e"], [0.5, "#8ab7c8"], [1.0, "#1f5f86"]],
        "digits": 0,
        "suffix": " mm",
        "story": "Lower seasonal rainfall increases reliance on stored soil water and timely rain.",
    },
    "avg_hot_days": {
        "label": "Days ≥35°C",
        "colorbar": "5-yr mean (days)",
        "colorscale": [[0.0, "#f1dfbd"], [0.5, "#d98e54"], [1.0, "#9e3d2c"]],
        "digits": 1,
        "suffix": " days",
        "story": "More days ≥35°C raise heat exposure during pollination and grain fill.",
    },
}
NDVI_SCALE = [
    [0.0, "#f7f6e8"],
    [0.45, "#d4e3b5"],
    [0.8, "#86b58a"],
    [1.0, "#317558"],
]


# ---------------------------------------------------------------------------
# formatting and scope helpers
# ---------------------------------------------------------------------------
def fmt_num(value: Any, digits: int = 1, suffix: str = "") -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number:,.{digits}f}{suffix}"


def _none_if_nan(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def grower_color(slug: str, order: list[str] | None = None) -> str:
    if slug in GROWER_COLOR_MAP:
        return GROWER_COLOR_MAP[slug]
    if order and slug in order:
        return GROWER_FALLBACK_COLORS[order.index(slug) % len(GROWER_FALLBACK_COLORS)]
    return GROWER_FALLBACK_COLORS[0]


def grower_short(display_name: str) -> str:
    return re.sub(r"\s+Grower\s+\d+$", "", str(display_name)).strip() or str(display_name)


def _segment_label(data: Any, year: Any) -> str:
    if year in (None, "all", ""):
        years = [int(y) for y in data.years]
        return f"{len(years)}-year average ({min(years)}–{max(years)})"
    return f"{int(year)} growing season"


def _year_short(year: Any) -> str:
    return "5-yr mean" if year in (None, "all", "") else f"{int(year)} season"


def _filtered_weather(data: Any, fields_scope: pd.DataFrame, year: Any) -> pd.DataFrame:
    ids = set(fields_scope["field_id"].astype(str))
    frame = data.weather[data.weather["field_id"].astype(str).isin(ids)].copy()
    if year not in (None, "all", ""):
        frame = frame[frame["year"] == int(year)].copy()
    return frame


def _grower_climate_stats(data: Any, fields_scope: pd.DataFrame, year: Any) -> pd.DataFrame:
    weather = _filtered_weather(data, fields_scope, year)
    if weather.empty:
        return pd.DataFrame(columns=["precip_mm", "gdd", "hot_days", "wet_days", "dry_spell_max"])
    return weather.groupby("grower", as_index=True).agg(
        precip_mm=("precip_mm", "mean"),
        gdd=("gdd", "mean"),
        hot_days=("hot_days", "mean"),
        wet_days=("wet_days", "mean"),
        dry_spell_max=("dry_spell_max", "mean"),
    )


def _apply_base_layout(
    fig: go.Figure,
    *,
    height: int,
    showlegend: bool = True,
    margin: dict[str, int] | None = None,
    legend_y: float = 1.02,
) -> None:
    fig.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=PLOT_FONT, size=12, color=INK),
        margin=margin or dict(l=62, r=24, t=30 if showlegend else 20, b=52),
        showlegend=showlegend,
        colorway=[grower_color("ia-grower-01"), grower_color("il-grower-01"), grower_color("ne-grower-01")],
        hoverlabel=dict(
            bgcolor="#1d3325",
            font=dict(color="#ffffff", family=PLOT_FONT, size=12),
            bordercolor="#1d3325",
        ),
    )
    if showlegend:
        fig.update_layout(
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=legend_y,
                xanchor="right",
                x=1.0,
                bgcolor="rgba(0,0,0,0)",
                font=dict(size=10.5),
            )
        )


def _style_cartesian(fig: go.Figure, *, xgrid: bool = True, ygrid: bool = True) -> None:
    fig.update_xaxes(
        showgrid=xgrid,
        gridcolor=GRID,
        gridwidth=1,
        zeroline=False,
        showline=True,
        linecolor=LINE,
        tickfont=dict(size=10.5, color=MUTED),
        title_font=dict(size=11.5, color=MUTED),
        automargin=True,
    )
    fig.update_yaxes(
        showgrid=ygrid,
        gridcolor=GRID,
        gridwidth=1,
        zeroline=False,
        showline=False,
        tickfont=dict(size=10.5, color=MUTED),
        title_font=dict(size=11.5, color=MUTED),
        automargin=True,
    )


def _empty_figure(message: str, height: int = 330) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font=dict(family=PLOT_FONT, size=13, color=MUTED),
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    _apply_base_layout(fig, height=height, showlegend=False)
    return fig


# ---------------------------------------------------------------------------
# KPI cards, findings, actions, insights
# ---------------------------------------------------------------------------
def compute_kpis(data: Any, fields_scope: pd.DataFrame, year: Any) -> tuple[list[dict[str, str]], str]:
    n_fields = int(len(fields_scope))
    n_growers = int(fields_scope["grower"].nunique())
    n_farms = int(fields_scope["farm"].nunique())
    total_acres = float(fields_scope["area_acres"].sum())
    soil_mean = float(fields_scope["soil_health_score"].mean())
    soil_min = float(fields_scope["soil_health_score"].min())
    soil_max = float(fields_scope["soil_health_score"].max())

    weather = _filtered_weather(data, fields_scope, year)
    mean_precip = float(weather["precip_mm"].mean()) if not weather.empty else float("nan")
    mean_hot = float(weather["hot_days"].mean()) if not weather.empty else float("nan")
    covered = fields_scope[
        fields_scope["has_ndvi"].fillna(False) & fields_scope["ndvi_peak_mean"].notna()
    ]
    ndvi_value = fmt_num(covered["ndvi_peak_mean"].mean(), 2) if len(covered) else "—"
    ndvi_sub = (
        f"{len(covered)} of {n_fields} fields · Sentinel-2"
        if len(covered)
        else "No Sentinel-2 coverage in scope"
    )
    year_short = _short_year(year)
    cards = [
        {
            "label": "Fields in scope",
            "value": f"{n_fields}",
            "sub": f"{n_growers} grower(s) · {n_farms} farm(s)",
            "accent": "#2f6b4f",
        },
        {
            "label": "Total acreage",
            "value": fmt_num(total_acres, 1),
            "sub": "Boundary-reported acres",
            "accent": "#5f8f67",
        },
        {
            "label": "Soil Health Score",
            "value": fmt_num(soil_mean, 1),
            "sub": f"Range {soil_min:.0f}–{soil_max:.0f} · 0–100 index",
            "accent": "#264f38",
        },
        {
            "label": "Season precipitation",
            "value": fmt_num(mean_precip, 0),
            "sub": f"{year_short} · mm, Apr–Oct",
            "accent": "#2c6e8f",
        },
        {
            "label": "Days ≥35°C",
            "value": fmt_num(mean_hot, 1),
            "sub": f"{year_short} · heat-stress days",
            "accent": "#b4523d",
        },
        {
            "label": "Peak NDVI average",
            "value": ndvi_value,
            "sub": ndvi_sub,
            "accent": "#5f8f67",
        },
    ]
    scope_label = (
        "All growers in this build"
        if fields_scope["grower"].nunique() > 1
        else f"{fields_scope['grower_name'].iloc[0]} (all fields)"
    )
    note = (
        f"Viewing {scope_label} · {n_fields} fields, {total_acres:,.1f} acres. "
        f"Year-sensitive cards use {_segment_label(data, year).lower()}; soil and rotation "
        "metrics use all available history. NDVI uses only fields with real Sentinel-2 scenes."
    )
    return cards, note


def _short_year(year: Any) -> str:
    return "5-yr mean" if year in (None, "all", "") else f"{int(year)} season"


def build_findings(data: Any, fields_scope: pd.DataFrame, year: Any) -> list[tuple[str, str]]:
    n_fields = len(fields_scope)
    soil_low = fields_scope.loc[fields_scope["soil_health_score"].idxmin()]
    soil_high = fields_scope.loc[fields_scope["soil_health_score"].idxmax()]
    soil_mean = float(fields_scope["soil_health_score"].mean())

    gstats = _grower_climate_stats(data, fields_scope, year)
    weather = _filtered_weather(data, fields_scope, year)
    label = _segment_label(data, year)
    if len(gstats) > 1:
        hottest = gstats["hot_days"].idxmax()
        coolest = gstats["hot_days"].idxmin()
        driest = gstats["precip_mm"].idxmin()
        wettest = gstats["precip_mm"].idxmax()
        climate_text = (
            f"{label}: {data.grower_display(hottest)} averages {gstats.loc[hottest, 'hot_days']:.1f} "
            f"days ≥35°C versus {gstats.loc[coolest, 'hot_days']:.1f} in "
            f"{data.grower_display(coolest)}; seasonal rainfall ranges from "
            f"{gstats.loc[driest, 'precip_mm']:.0f} mm ({data.grower_display(driest)}) to "
            f"{gstats.loc[wettest, 'precip_mm']:.0f} mm ({data.grower_display(wettest)})."
        )
    else:
        mean_row = weather[["precip_mm", "gdd", "hot_days", "dry_spell_max"]].mean()
        climate_text = (
            f"{label}: fields average {mean_row['precip_mm']:.0f} mm rainfall, "
            f"{mean_row['gdd']:,.0f} GDD and {mean_row['hot_days']:.1f} days ≥35°C; "
            f"the longest average dry spell is {mean_row['dry_spell_max']:.1f} days."
        )

    continuous = fields_scope.loc[
        fields_scope["continuous_corn"].fillna(False), "field_id"
    ].tolist()
    if continuous:
        rotation_text = (
            f"{len(continuous)} of {n_fields} fields are continuous corn across CDL "
            f"2019–2023 ({', '.join(continuous)}); the other {n_fields - len(continuous)} "
            "fields include more than one crop."
        )
    else:
        rotation_text = (
            f"All {n_fields} fields include at least two crops in CDL 2019–2023; every field "
            "follows a corn–soybean pattern, so rotation diversity does not separate fields in this scope."
        )

    covered = fields_scope[
        fields_scope["has_ndvi"].fillna(False) & fields_scope["ndvi_peak_mean"].notna()
    ]
    if len(covered):
        low_ndvi = covered.loc[covered["ndvi_peak_mean"].idxmin()]
        high_ndvi = covered.loc[covered["ndvi_peak_mean"].idxmax()]
        ndvi_text = (
            f"Sentinel-2 covers {len(covered)} of {n_fields} fields in scope. Five-year mean "
            f"peak NDVI is {covered['ndvi_peak_mean'].mean():.2f} (range "
            f"{low_ndvi['ndvi_peak_mean']:.2f} on {low_ndvi['field_id']} to "
            f"{high_ndvi['ndvi_peak_mean']:.2f} on {high_ndvi['field_id']}). Treat it as an "
            "available-field indicator, not a whole-scope crop-health ranking."
        )
    else:
        ndvi_text = (
            f"No Sentinel-2 NDVI scenes cover the selected fields (0 of {n_fields}); crop health "
            "is not inferred from soil or weather."
        )

    findings = [
        (
            "Soil",
            f"Mean Soil Health Score is {soil_mean:.0f}/100 (range "
            f"{soil_low['soil_health_score']:.0f}–{soil_high['soil_health_score']:.0f}). "
            f"{soil_low['field_id']} scores lowest at {soil_low['soil_health_score']:.0f}, with "
            f"{str(soil_low['soil_constraint']).lower()} its weakest scoring component; "
            f"{soil_high['field_id']} scores highest at {soil_high['soil_health_score']:.0f}.",
        ),
        ("Climate", climate_text),
        ("Rotation", rotation_text),
        ("Crop health", ndvi_text),
    ]
    return findings


def build_actions(data: Any, fields_scope: pd.DataFrame, year: Any) -> list[tuple[str, str]]:
    n_fields = len(fields_scope)
    soil_low = fields_scope.loc[fields_scope["soil_health_score"].idxmin()]
    actions: list[tuple[str, str]] = [
        (
            "Verify the soil constraint first",
            f"Sample {soil_low['field_id']} first: its {str(soil_low['soil_constraint']).lower()} "
            f"component is the biggest drag on the screening score "
            f"({soil_low['soil_health_score']:.0f}/100). Confirm with lab results before changing "
            "lime, phosphorus, potassium or organic-matter plans.",
        )
    ]
    continuous = fields_scope.loc[
        fields_scope["continuous_corn"].fillna(False), "field_id"
    ].tolist()
    if continuous:
        actions.append(
            (
                "Diversify continuous-corn ground",
                f"Evaluate a soybean or cover-crop rotation on {', '.join(continuous)}. "
                "All lack a second crop in 2019–2023 CDL history, so they carry less rotation "
                "diversity than the rest of the operation.",
            )
        )
    else:
        actions.append(
            (
                "Protect rotation diversity",
                "Every field in scope shows a corn–soybean pattern in 2019–2023. Preserve that "
                "diversity as a resilience advantage when planning the next crop.",
            )
        )

    gstats = _grower_climate_stats(data, fields_scope, year)
    weather = _filtered_weather(data, fields_scope, year)
    hottest_slug = gstats["hot_days"].idxmax()
    hottest_days = float(gstats.loc[hottest_slug, "hot_days"])
    if len(gstats) > 1:
        hot_slugs = [idx for idx, row in gstats.iterrows() if row["hot_days"] >= 10.0]
    else:
        hot_slugs = [hottest_slug] if hottest_days >= 10.0 else []
    if hot_slugs:
        names = ", ".join(
            data.grower_display(slug) if len(hot_slugs) == 1 else data.grower_short(data.grower_display(slug))
            for slug in hot_slugs
        )
        actions.append(
            (
                "Manage heat and water risk",
                f"{names} average {hottest_days:.1f} days ≥35°C per growing season. Prioritize "
                "irrigation scheduling, residue cover and heat-tolerant hybrid placement, and "
                "check water-limited zones in the field map.",
            )
        )
    else:
        wettest_slug = gstats["precip_mm"].idxmax()
        wettest_mm = float(gstats.loc[wettest_slug, "precip_mm"])
        if wettest_mm >= 600:
            actions.append(
                (
                    "Manage water and field traffic",
                    f"{data.grower_display(wettest_slug)} receives the most seasonal rainfall "
                    f"({wettest_mm:.0f} mm) while heat stress stays low. Focus on drainage, traffic "
                    "timing and nutrient placement during wet windows.",
                )
            )
        else:
            actions.append(
                (
                    "Monitor dry spells and heat",
                    f"Heat stress is modest (up to {hottest_days:.1f} days ≥35°C) and rainfall "
                    f"averages {weather['precip_mm'].mean():.0f} mm. Track dry-spell timing and "
                    "preserve residue cover to protect stored soil water.",
                )
            )

    covered = fields_scope[
        fields_scope["has_ndvi"].fillna(False) & fields_scope["ndvi_peak_mean"].notna()
    ]
    if len(covered) < n_fields:
        actions.append(
            (
                "Close the crop-health coverage gap",
                f"Sentinel-2 NDVI covers {len(covered)} of {n_fields} fields in this scope. "
                "Extend scene ingestion to the remaining fields before using NDVI to prioritize "
                "scouting across the whole operation.",
            )
        )
    else:
        actions.append(
            (
                "Use NDVI as a scouting trigger",
                "Coverage is complete in this scope. Pair NDVI peaks and dips with soil and "
                "weather context before making field-level decisions.",
            )
        )
    return actions


def build_climate_insight(data: Any, fields_scope: pd.DataFrame, year: Any) -> dict[str, Any]:
    weather = _filtered_weather(data, fields_scope, year)
    gstats = _grower_climate_stats(data, fields_scope, year)
    label = _segment_label(data, year)
    stats = [
        ("Season precipitation", fmt_num(weather["precip_mm"].mean(), 0, " mm")),
        ("Growing degree days", fmt_num(weather["gdd"].mean(), 0)),
        ("Heat-stress days", fmt_num(weather["hot_days"].mean(), 1)),
    ]
    if len(gstats) > 1:
        hottest = gstats["hot_days"].idxmax()
        driest = gstats["precip_mm"].idxmin()
        wettest = gstats["precip_mm"].idxmax()
        text = (
            f"{label}: fields average {weather['precip_mm'].mean():.0f} mm precipitation and "
            f"{weather['gdd'].mean():,.0f} GDD. {data.grower_display(hottest)} has the highest heat "
            f"exposure ({gstats.loc[hottest, 'hot_days']:.1f} days ≥35°C); "
            f"{data.grower_display(driest)} is driest ({gstats.loc[driest, 'precip_mm']:.0f} mm) "
            f"and {data.grower_display(wettest)} is wettest "
            f"({gstats.loc[wettest, 'precip_mm']:.0f} mm)."
        )
    else:
        row = gstats.iloc[0]
        text = (
            f"{label}: {len(fields_scope)} fields average {row['precip_mm']:.0f} mm precipitation, "
            f"{row['gdd']:,.0f} GDD and {row['hot_days']:.1f} days ≥35°C, with a mean longest dry "
            f"spell of {row['dry_spell_max']:.1f} days."
        )
    secondary = (
        "NASA POWER weather is gridded at field centroids; fields on the same farm share nearly "
        "identical values, so regional and year-to-year differences are more reliable than "
        "field-to-field climate ranking. Weather connects to outcomes through heat exposure, "
        "rainfall timing and stored soil water; it is not a yield prediction."
    )
    return {"text": text, "secondary": secondary, "stats": stats, "label": label}


def build_ndvi_insight(data: Any, fields_scope: pd.DataFrame) -> dict[str, Any]:
    n_total = len(fields_scope)
    covered = fields_scope[
        fields_scope["has_ndvi"].fillna(False) & fields_scope["ndvi_peak_mean"].notna()
    ]
    coverage_parts = []
    for slug in [g for g in data.grower_order if g in set(fields_scope["grower"])]:
        sub = fields_scope[fields_scope["grower"] == slug]
        n_cov = int((sub["has_ndvi"].fillna(False) & sub["ndvi_peak_mean"].notna()).sum())
        coverage_parts.append(f"{grower_short(data.grower_display(slug))} {n_cov}/{len(sub)}")
    coverage_text = ", ".join(coverage_parts)
    if len(covered):
        low_row = covered.loc[covered["ndvi_peak_mean"].idxmin()]
        high_row = covered.loc[covered["ndvi_peak_mean"].idxmax()]
        stats = [
            ("Covered fields", f"{len(covered)} of {n_total}"),
            ("5-yr mean peak NDVI", fmt_num(covered["ndvi_peak_mean"].mean(), 2)),
            ("Field range", f"{low_row['ndvi_peak_mean']:.2f}–{high_row['ndvi_peak_mean']:.2f}"),
        ]
        text = (
            f"Coverage: {coverage_text}. Across the fields with real Sentinel-2 scenes, the "
            f"five-year mean peak NDVI is {covered['ndvi_peak_mean'].mean():.2f}. "
            f"{high_row['field_id']} has the highest five-year mean peak ({high_row['ndvi_peak_mean']:.2f}); "
            f"{low_row['field_id']} has the lowest ({low_row['ndvi_peak_mean']:.2f}). "
            "Peak NDVI is the maximum Apr 1–Oct 31 scene mean per field-year, which is less "
            "sensitive than the seasonal mean to uneven scene counts."
        )
    else:
        stats = [("Covered fields", f"0 of {n_total}"), ("5-yr mean peak NDVI", "—"), ("Coverage", "None")]
        text = (
            f"No Sentinel-2 NDVI scenes are available for the selected grower(s) "
            f"({coverage_text}). Crop health is not inferred or imputed."
        )
    note = (
        "NDVI is partial by design in this runtime: only fields with downloaded Sentinel-2 scenes "
        "are shown. Scene means are clipped to field boundaries; no values are synthesized for "
        "uncovered fields. Use NDVI as a scouting signal, not a yield forecast."
    )
    return {"text": text, "note": note, "stats": stats}


# ---------------------------------------------------------------------------
# soil and rotation charts
# ---------------------------------------------------------------------------
def build_soil_component_figure(data: Any, fields_scope: pd.DataFrame) -> go.Figure:
    ids = set(fields_scope["field_id"].astype(str))
    soil = data.soil[data.soil["field_id"].astype(str).isin(ids)].copy()
    order = fields_scope.sort_values("soil_health_score", ascending=False)["field_id"].tolist()
    soil = soil.set_index("field_id").reindex(order).reset_index()
    if soil.empty or soil["soil_health_score"].isna().all():
        return _empty_figure("No soil health data for the selected fields", height=320)
    labels = [f"{row.field_id}  ({row.soil_health_score:.0f})" for row in soil.itertuples()]
    fig = go.Figure()
    for key, color in SOIL_COMPONENT_COLORS.items():
        raw_col, raw_label, digits = SOIL_UNITS[key]
        if raw_col in soil.columns:
            if key == "drainage":
                raw_values = [str(v) for v in soil[raw_col].fillna("Unknown").tolist()]
                raw_prefix = "Drainage class"
            else:
                raw_values = [
                    f"{float(v):.{digits}f}" if pd.notna(v) else "—" for v in soil[raw_col]
                ]
                raw_prefix = raw_label
        else:
            raw_values = ["—"] * len(soil)
            raw_prefix = raw_label
        weight = data.manifest["parameters"]["soil_weights"][key]
        label = {
            "om": "Organic matter",
            "ph": "pH",
            "cec": "CEC",
            "awc": "Available water",
            "drainage": "Drainage",
        }[key]
        raw_hover = (
            f"<br>{raw_prefix}: %{{customdata}}" if key == "drainage" else f"<br>{raw_prefix}: %{{customdata}}"
        )
        fig.add_trace(
            go.Bar(
                y=labels,
                x=soil[f"{key}_pts"],
                orientation="h",
                name=f"{label} ({weight:.0%})",
                marker=dict(color=color, line=dict(width=0)),
                customdata=raw_values,
                hovertemplate=(
                    "<b>%{y}</b><br>"
                    f"{label} contribution: %{{x:.1f}} pts"
                    f"{raw_hover}<extra></extra>"
                ),
            )
        )
    n = len(labels)
    _apply_base_layout(
        fig,
        height=max(360, 110 + 26 * n),
        margin=dict(l=118, r=22, t=32, b=54),
    )
    fig.update_layout(barmode="stack")
    _style_cartesian(fig, xgrid=True, ygrid=False)
    fig.update_xaxes(title_text="Weighted score points (total = 0–100)", range=[0, 100])
    fig.update_yaxes(autorange="reversed", tickfont=dict(size=10 if n > 18 else 11))
    return fig


def build_soil_scatter_figure(data: Any, fields_scope: pd.DataFrame) -> go.Figure:
    if fields_scope.empty or fields_scope["soil_om_pct"].isna().all():
        return _empty_figure("No soil properties for the selected fields")
    fig = go.Figure()
    awc = fields_scope["soil_awc_in"].astype(float)
    awc_min, awc_max = float(awc.min()), float(awc.max())

    def marker_size(value: float) -> float:
        if awc_max <= awc_min:
            return 16.0
        return 9.0 + 18.0 * (float(value) - awc_min) / (awc_max - awc_min)

    for slug in [g for g in data.grower_order if g in set(fields_scope["grower"])]:
        sub = fields_scope[fields_scope["grower"] == slug].sort_values("field_id")
        if sub.empty:
            continue
        color = grower_color(slug, data.grower_order)
        customdata = [
            [
                str(row.field_id),
                f"{row.soil_health_score:.1f}",
                f"{row.soil_ph:.2f}",
                f"{row.soil_awc_in:.1f}",
                str(row.drainage_class),
            ]
            for row in sub.itertuples()
        ]
        fig.add_trace(
            go.Scatter(
                x=sub["soil_om_pct"],
                y=sub["soil_cec"],
                mode="markers",
                name=data.grower_display(slug),
                marker=dict(
                    size=[marker_size(v) for v in sub["soil_awc_in"]],
                    color=color,
                    opacity=0.84,
                    line=dict(width=1.5, color="#ffffff"),
                    sizemode="diameter",
                ),
                customdata=customdata,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Organic matter: %{x:.1f}% · CEC: %{y:.1f}<br>"
                    "Soil score: %{customdata[1]} · pH: %{customdata[2]}<br>"
                    "AWC: %{customdata[3]} in · %{customdata[4]}<extra></extra>"
                ),
            )
        )
    _apply_base_layout(fig, height=420, margin=dict(l=58, r=22, t=34, b=52))
    _style_cartesian(fig)
    fig.update_xaxes(title_text="Soil organic matter (%)")
    fig.update_yaxes(title_text="CEC (meq/100 g)")
    return fig


def build_crop_mix_figure(data: Any, fields_scope: pd.DataFrame) -> go.Figure:
    ids = set(fields_scope["field_id"].astype(str))
    sub = data.crop_mix[data.crop_mix["field_id"].astype(str).isin(ids)].copy()
    if sub.empty:
        return _empty_figure("No CDL crop history for the selected fields")
    avg = sub.groupby("field_id", as_index=False).agg(
        corn_pct=("corn_pct", "mean"),
        soybean_pct=("soybean_pct", "mean"),
        other_pct=("other_pct", "mean"),
    )
    avg = avg.merge(
        fields_scope[["field_id", "rotation_sequence"]], on="field_id", how="left"
    )
    avg = avg.sort_values(["corn_pct", "field_id"], ascending=[False, True]).reset_index(drop=True)
    labels = avg["field_id"].tolist()
    sequences = [str(v) for v in avg["rotation_sequence"].fillna("")] 
    fig = go.Figure()
    for key, label, color in [
        ("corn_pct", "Corn", "#c58b2b"),
        ("soybean_pct", "Soybeans", "#2f6b4f"),
        ("other_pct", "Other classes", "#b7c2b7"),
    ]:
        fig.add_trace(
            go.Bar(
                y=labels,
                x=avg[key],
                orientation="h",
                name=label,
                marker=dict(color=color, line=dict(width=0)),
                customdata=sequences,
                hovertemplate=(
                    "<b>%{y}</b><br>"
                    f"{label}: %{{x:.1f}}% of CDL pixels<br>"
                    "Rotation: %{customdata}<extra></extra>"
                ),
            )
        )
    n = len(labels)
    years_label = f"{min(data.cdl_years)}–{max(data.cdl_years)}"
    _apply_base_layout(
        fig,
        height=max(360, 110 + 26 * n),
        margin=dict(l=84, r=22, t=32, b=54),
    )
    fig.update_layout(barmode="stack")
    _style_cartesian(fig, xgrid=True, ygrid=False)
    fig.update_xaxes(title_text=f"Average share of CDL pixels, {years_label} (%)", range=[0, 100])
    fig.update_yaxes(autorange="reversed", tickfont=dict(size=10 if n > 18 else 11))
    return fig


# ---------------------------------------------------------------------------
# geospatial map
# ---------------------------------------------------------------------------
def format_metric_value(metric: str, value: Any) -> str:
    cfg = MAP_METRICS[metric]
    if metric == "crop_diversity":
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "—"
        if not math.isfinite(number):
            return "—"
        return f"{number:.0f} crop" + ("" if number == 1 else "s")
    return fmt_num(value, int(cfg["digits"]), str(cfg["suffix"]))


def build_map_insight(data: Any, fields_scope: pd.DataFrame, metric: str) -> dict[str, str]:
    cfg = MAP_METRICS[metric]
    values = fields_scope[metric].astype(float)
    min_row = fields_scope.loc[values.idxmin()]
    max_row = fields_scope.loc[values.idxmax()]
    if metric == "crop_diversity":
        one = fields_scope.loc[values <= 1, "field_id"].tolist()
        text = (
            f"{len(one)} of {len(fields_scope)} fields are continuous corn (1 crop) and "
            f"{len(fields_scope) - len(one)} have two crops. "
            f"Single-crop fields: {', '.join(one) if one else 'none'}. {cfg['story']}"
        )
    else:
        text = (
            f"Hover a field for values. Range: {format_metric_value(metric, min_row[metric])} "
            f"on {min_row['field_id']} to {format_metric_value(metric, max_row[metric])} "
            f"on {max_row['field_id']}; mean {format_metric_value(metric, values.mean())}. "
            f"{cfg['story']}"
        )
    return {"label": str(cfg["label"]), "text": text}


def build_map_figure(data: Any, fields_scope: pd.DataFrame, metric: str) -> go.Figure:
    cfg = MAP_METRICS[metric]
    ids = set(fields_scope["field_id"].astype(str))
    geojson = {
        "type": "FeatureCollection",
        "features": [
            feature
            for feature in data.boundaries["features"]
            if feature["properties"]["field_id"] in ids
        ],
    }
    present = [g for g in data.grower_order if g in set(fields_scope["grower"])]
    n = len(present)
    if n == 0:
        return _empty_figure("No fields to map")
    columns = max(1, n)
    fig = make_subplots(
        rows=1,
        cols=columns,
        specs=[[{"type": "geo"}] * columns],
        subplot_titles=[
            f"{grower_short(data.grower_display(slug))} · "
            f"{len(fields_scope[fields_scope['grower'] == slug])} fields"
            for slug in present
        ],
        horizontal_spacing=0.015 if columns > 1 else 0.0,
    )
    values = fields_scope[metric].astype(float)
    if "fixed_range" in cfg:
        cmin, cmax = cfg["fixed_range"]
    else:
        cmin, cmax = float(values.min()), float(values.max())
        if math.isclose(cmin, cmax):
            pad = max(abs(cmin) * 0.05, 0.5)
            cmin, cmax = cmin - pad, cmax + pad
    zoom_scale = {1: 62.0, 2: 52.0}.get(columns, 42.0)
    for col_index, slug in enumerate(present, start=1):
        sub = fields_scope[fields_scope["grower"] == slug].sort_values("field_id")
        center_lon = float((sub["centroid_lon"].min() + sub["centroid_lon"].max()) / 2.0)
        center_lat = float((sub["centroid_lat"].min() + sub["centroid_lat"].max()) / 2.0)
        hover_texts = []
        for row in sub.itertuples():
            hover_texts.append(
                f"<b>{row.field_id}</b> · {row.grower_name}<br>"
                f"{row.county} County, {row.state} · {row.area_acres:,.0f} ac<br>"
                f"{cfg['label']}: <b>{format_metric_value(metric, getattr(row, metric))}</b><br>"
                f"Soil Health {row.soil_health_score:.1f} · OM {row.soil_om_pct:.1f}% · "
                f"pH {row.soil_ph:.2f}<br>"
                f"Rotation: {row.rotation_sequence}<br>"
                f"5-yr climate: {row.avg_precip_mm:.0f} mm · {row.avg_hot_days:.1f} days ≥35°C"
            )
        colorbar = None
        if col_index == 1:
            colorbar = dict(
                title=dict(text=str(cfg["colorbar"]), side="right", font=dict(size=10.5)),
                thickness=12,
                len=0.64 if columns > 1 else 0.72,
                x=1.01,
                y=0.5,
                tickfont=dict(size=10),
                tickformat=f".{int(cfg['digits'])}f",
                outlinewidth=0,
            )
            if "colorbar_ticks" in cfg:
                tickvals, ticktext = cfg["colorbar_ticks"]
                colorbar["tickvals"] = tickvals
                colorbar["ticktext"] = ticktext
                colorbar["tickformat"] = None
        fig.add_trace(
            go.Choropleth(
                geojson=geojson,
                locations=sub["field_id"].tolist(),
                z=sub[metric].tolist(),
                featureidkey="properties.field_id",
                colorscale=cfg["colorscale"],
                zmin=cmin,
                zmax=cmax,
                showscale=col_index == 1,
                colorbar=colorbar,
                marker_line_width=1.0,
                marker_line_color="#ffffff",
                text=hover_texts,
                hovertemplate="%{text}<extra></extra>",
            ),
            row=1,
            col=col_index,
        )
        fig.add_trace(
            go.Scattergeo(
                lon=sub["centroid_lon"].tolist(),
                lat=sub["centroid_lat"].tolist(),
                text=sub["field_id"].tolist(),
                mode="markers+text",
                textposition="top center",
                textfont=dict(size=9, color="#16251c", family=PLOT_FONT),
                marker=dict(size=0.8, color="rgba(0,0,0,0)"),
                hoverinfo="skip",
                showlegend=False,
            ),
            row=1,
            col=col_index,
        )
        geo_key = "geo" if col_index == 1 else f"geo{col_index}"
        getattr(fig.layout, geo_key).update(
            scope="usa",
            projection_type="albers usa",
            center=dict(lon=center_lon, lat=center_lat),
            projection_scale=zoom_scale,
            showland=True,
            landcolor="#eef2ea",
            showlakes=False,
            showocean=False,
            showcountries=True,
            countrycolor="#b6c1b6",
            countrywidth=0.8,
            showsubunits=True,
            subunitcolor="#cbd5c8",
            subunitwidth=0.8,
            showcoastlines=False,
            showframe=False,
            bgcolor="rgba(0,0,0,0)",
            resolution=50,
        )
    for annotation in fig.layout.annotations:
        annotation.font = dict(size=12.5, color=INK, family=PLOT_FONT)
    height = 540 if n == 1 else (400 if n == 2 else 330)
    _apply_base_layout(
        fig,
        height=height,
        showlegend=False,
        margin=dict(l=8, r=88, t=44, b=6),
    )
    return fig


# ---------------------------------------------------------------------------
# climate charts
# ---------------------------------------------------------------------------
def _annual_climate(data: Any, fields_scope: pd.DataFrame) -> pd.DataFrame:
    ids = set(fields_scope["field_id"].astype(str))
    weather = data.weather[data.weather["field_id"].astype(str).isin(ids)].copy()
    return (
        weather.groupby(["grower", "year"], as_index=False)
        .agg(
            precip_mm=("precip_mm", "mean"),
            gdd=("gdd", "mean"),
            hot_days=("hot_days", "mean"),
        )
        .sort_values(["grower", "year"])
    )


def build_climate_trend_figure(data: Any, fields_scope: pd.DataFrame, year: Any) -> go.Figure:
    annual = _annual_climate(data, fields_scope)
    if annual.empty:
        return _empty_figure("No weather data for the selected fields")
    present = [g for g in data.grower_order if g in set(annual["grower"])]
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.12,
        row_heights=[0.52, 0.48],
    )
    for slug in present:
        sub = annual[annual["grower"] == slug].sort_values("year")
        color = grower_color(slug, data.grower_order)
        name = data.grower_display(slug)
        fig.add_trace(
            go.Scatter(
                x=sub["year"],
                y=sub["precip_mm"],
                mode="lines+markers",
                name=name,
                legendgroup=slug,
                line=dict(color=color, width=2.4),
                marker=dict(size=7, color=color, line=dict(width=1.2, color="#ffffff")),
                hovertemplate=(
                    f"<b>{name}</b><br>%{{x}} season · %{{y:.1f}} mm precipitation<extra></extra>"
                ),
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=sub["year"],
                y=sub["hot_days"],
                mode="lines+markers",
                name=name,
                legendgroup=slug,
                showlegend=False,
                line=dict(color=color, width=2.4),
                marker=dict(size=7, color=color, line=dict(width=1.2, color="#ffffff")),
                hovertemplate=(
                    f"<b>{name}</b><br>%{{x}} season · %{{y:.1f}} days ≥35°C<extra></extra>"
                ),
            ),
            row=2,
            col=1,
        )
    years = sorted(int(y) for y in annual["year"].unique())
    if year not in (None, "all", ""):
        try:
            selected = int(year)
        except (TypeError, ValueError):
            selected = None
        if selected in years:
            for row in (1, 2):
                fig.add_vline(
                    x=selected,
                    line_width=1.2,
                    line_dash="dot",
                    line_color="#7d8f81",
                    row=row,
                    col=1,
                )
    _apply_base_layout(
        fig,
        height=470,
        margin=dict(l=66, r=24, t=34, b=48),
    )
    _style_cartesian(fig)
    fig.update_xaxes(
        showgrid=False,
        dtick=1,
        tickmode="array",
        tickvals=years,
        ticktext=[str(y) for y in years],
        range=[min(years) - 0.25, max(years) + 0.25],
    )
    fig.update_xaxes(title_text="Growing season", row=2, col=1)
    fig.update_yaxes(title_text="Precipitation (mm)", row=1, col=1)
    fig.update_yaxes(title_text="Days ≥35°C", row=2, col=1, rangemode="tozero")
    return fig


def build_climate_snapshot_figure(
    data: Any, fields_scope: pd.DataFrame, year: Any
) -> go.Figure:
    gstats = _grower_climate_stats(data, fields_scope, year)
    present = [g for g in data.grower_order if g in gstats.index]
    if not present:
        return _empty_figure("No weather summary for the selected fields")
    fig = go.Figure()
    for slug in present:
        row = gstats.loc[slug]
        color = grower_color(slug, data.grower_order)
        name = data.grower_display(slug)
        short = grower_short(name)
        size = float(15 + min(20, float(row["hot_days"]) * 1.1))
        fig.add_trace(
            go.Scatter(
                x=[float(row["precip_mm"])],
                y=[float(row["gdd"])],
                mode="markers+text",
                name=name,
                text=[short],
                textposition="top center",
                textfont=dict(size=11, color=INK, family=PLOT_FONT),
                marker=dict(
                    size=size,
                    color=color,
                    opacity=0.88,
                    line=dict(width=2, color="#ffffff"),
                    sizemode="diameter",
                ),
                hovertemplate=(
                    f"<b>{name}</b><br>"
                    f"Precipitation: {row['precip_mm']:.1f} mm<br>"
                    f"GDD: {row['gdd']:,.0f}<br>"
                    f"Days ≥35°C: {row['hot_days']:.1f}<br>"
                    f"Wet days: {row['wet_days']:.1f}<extra></extra>"
                ),
            )
        )
    _apply_base_layout(fig, height=390, margin=dict(l=64, r=26, t=34, b=54))
    _style_cartesian(fig)
    fig.update_xaxes(title_text="Growing-season precipitation (mm)")
    fig.update_yaxes(title_text="GDD (base 10°C, cap 30°C)")
    return fig


# ---------------------------------------------------------------------------
# NDVI heatmap and field table
# ---------------------------------------------------------------------------
def build_ndvi_figure(data: Any, fields_scope: pd.DataFrame) -> go.Figure:
    ids = set(fields_scope["field_id"].astype(str))
    sub = data.ndvi_year[data.ndvi_year["field_id"].astype(str).isin(ids)].copy()
    if sub.empty:
        return _empty_figure(
            "No Sentinel-2 NDVI scenes are available for the selected grower(s)", height=340
        )
    fields_order = [
        fid
        for fid in fields_scope["field_id"].astype(str).tolist()
        if fid in set(sub["field_id"].astype(str))
    ]
    years = sorted(int(y) for y in sub["year"].unique())
    peak = sub.pivot(index="field_id", columns="year", values="peak_ndvi").reindex(
        index=fields_order, columns=years
    )
    season = sub.pivot(index="field_id", columns="year", values="seasonal_mean_ndvi").reindex(
        index=fields_order, columns=years
    )
    scenes = sub.pivot(index="field_id", columns="year", values="scene_count").reindex(
        index=fields_order, columns=years
    )
    dates = sub.pivot(index="field_id", columns="year", values="peak_date").reindex(
        index=fields_order, columns=years
    )
    z = peak.to_numpy(dtype=float)
    text: list[list[str]] = []
    customdata: list[list[list[str]]] = []
    for i, _fid in enumerate(fields_order):
        text_row: list[str] = []
        custom_row: list[list[str]] = []
        for j, _yr in enumerate(years):
            value = z[i, j]
            if math.isfinite(value):
                text_row.append(f"{value:.2f}")
                season_value = season.iloc[i, j]
                custom_row.append(
                    [
                        f"{float(season_value):.3f}" if pd.notna(season_value) else "—",
                        str(int(scenes.iloc[i, j])) if pd.notna(scenes.iloc[i, j]) else "0",
                        str(dates.iloc[i, j]) if pd.notna(dates.iloc[i, j]) else "—",
                    ]
                )
            else:
                text_row.append("")
                custom_row.append(["—", "0", "—"])
        text.append(text_row)
        customdata.append(custom_row)
    finite = z[np.isfinite(z)]
    if finite.size:
        zmin = math.floor(float(finite.min()) * 20.0) / 20.0
        zmax = math.ceil(float(finite.max()) * 20.0) / 20.0
        if math.isclose(zmin, zmax):
            zmin, zmax = zmin - 0.05, zmax + 0.05
    else:
        zmin, zmax = 0.5, 0.9
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=[str(y) for y in years],
            y=fields_order,
            text=text,
            texttemplate="%{text}",
            textfont=dict(family=PLOT_FONT, size=11, color="#183123"),
            customdata=customdata,
            colorscale=NDVI_SCALE,
            zmin=zmin,
            zmax=zmax,
            xgap=3,
            ygap=3,
            colorbar=dict(
                title=dict(text="Peak NDVI", side="right", font=dict(size=10.5)),
                thickness=12,
                len=0.78,
                x=1.01,
                tickfont=dict(size=10),
                tickformat=".2f",
                outlinewidth=0,
            ),
            hovertemplate=(
                "<b>%{y} · %{x}</b><br>Peak NDVI: %{z:.3f}<br>"
                "Season mean: %{customdata[0]}<br>Scenes: %{customdata[1]}<br>"
                "Peak date: %{customdata[2]}<extra></extra>"
            ),
        )
    )
    _apply_base_layout(
        fig,
        height=max(320, 110 + 40 * len(fields_order)),
        showlegend=False,
        margin=dict(l=64, r=70, t=22, b=48),
    )
    fig.update_xaxes(title_text="Growing season", showgrid=False, type="category")
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(size=11))
    return fig


def build_table_records(fields_scope: pd.DataFrame) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for row in fields_scope.itertuples():
        records.append(
            {
                "grower_name": str(row.grower_name),
                "field_id": str(row.field_id),
                "state": str(row.state),
                "area_acres": _none_if_nan(row.area_acres),
                "latest_cdl_crop": str(row.latest_cdl_crop) if pd.notna(row.latest_cdl_crop) else "",
                "soil_health_score": _none_if_nan(row.soil_health_score),
                "soil_constraint": str(row.soil_constraint) if pd.notna(row.soil_constraint) else "",
                "soil_om_pct": _none_if_nan(row.soil_om_pct),
                "soil_ph": _none_if_nan(row.soil_ph),
                "soil_cec": _none_if_nan(row.soil_cec),
                "soil_awc_in": _none_if_nan(row.soil_awc_in),
                "drainage_class": str(row.drainage_class) if pd.notna(row.drainage_class) else "",
                "rotation_sequence": str(row.rotation_sequence),
                "avg_precip_mm": _none_if_nan(row.avg_precip_mm),
                "avg_gdd": _none_if_nan(row.avg_gdd),
                "avg_hot_days": _none_if_nan(row.avg_hot_days),
                "ndvi_peak_mean": _none_if_nan(row.ndvi_peak_mean),
            }
        )
    return records
