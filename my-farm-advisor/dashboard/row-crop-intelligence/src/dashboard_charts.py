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
    "mixed_field_score": {
        "label": "Mixed-field sampling score",
        "colorbar": "Mixed-field score (0–100)",
        "colorscale": [
            [0.0, "#b94e3b"],
            [0.35, "#e2ad60"],
            [0.60, "#f1dfb3"],
            [0.80, "#9fc38e"],
            [1.0, "#1f5a3d"],
        ],
        "digits": 1,
        "suffix": "",
        "fixed_range": (0.0, 100.0),
        "story": (
            "Fields at or above 60 are recommended for zone sampling (2–3 zones); "
            "below 60 one simple composite sample. Fields without real NDVI use the "
            "soil-only score and are tagged Partial — soil only; NDVI unavailable."
        ),
    },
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


def _natural_key(value: Any) -> tuple[int, str]:
    match = re.search(r"(\d+)$", str(value))
    return (int(match.group(1)) if match else 10**9, str(value))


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


def _ndvi_phrase(covered: pd.Series, total: int) -> str:
    covered = pd.to_numeric(covered, errors="coerce").dropna()
    if covered.empty:
        return "no NDVI coverage"
    return f"{covered.mean():.2f} ({len(covered)} of {total} fields covered)"


def build_context_insight(
    data: Any, fields_scope: pd.DataFrame, year: Any
) -> list[tuple[str, str]]:
    """Generate short, data-derived regional, climate and drainage context.

    These are descriptive readings of the current filtered scope, not causal
    claims; partial NDVI coverage and grower-confounded conditions are stated
    explicitly rather than filled in.
    """
    scope = fields_scope.copy()
    n_fields = len(scope)
    covered = scope[
        scope["has_ndvi"].fillna(False) & scope["ndvi_peak_mean"].notna()
    ]
    lat = pd.to_numeric(scope["centroid_lat"], errors="coerce")
    context: list[tuple[str, str]] = []

    # Geography: compare the northernmost and southernmost groups in scope.
    if scope["grower"].nunique() > 1:
        grouped = (
            scope.assign(_lat=lat)
            .groupby("grower", as_index=True)
            .agg(
                lat=("_lat", "mean"),
                om=("soil_om_pct", "mean"),
                ndvi=("ndvi_peak_mean", "mean"),
                ndvi_n=("ndvi_peak_mean", lambda s: int(s.notna().sum())),
                n=("field_id", "count"),
            )
            .dropna(subset=["lat"])
        )
        if len(grouped) >= 2:
            north_slug = grouped["lat"].idxmax()
            south_slug = grouped["lat"].idxmin()
            north = grouped.loc[north_slug]
            south = grouped.loc[south_slug]
            north_phrase = _ndvi_phrase(
                scope.loc[scope["grower"] == north_slug, "ndvi_peak_mean"],
                int(north["n"]),
            )
            south_phrase = _ndvi_phrase(
                scope.loc[scope["grower"] == south_slug, "ndvi_peak_mean"],
                int(south["n"]),
            )
            if int(north["ndvi_n"]) == 0 and int(south["ndvi_n"]) == 0:
                ndvi_sentence = (
                    "Neither group has Sentinel-2 NDVI coverage, so vegetation is not "
                    "inferred from location or soil."
                )
            else:
                ndvi_sentence = (
                    f"Covered-field peak NDVI is {north_phrase} vs. {south_phrase}."
                )
            geo_text = (
                f"By mean field latitude, the northernmost group "
                f"({data.grower_display(str(north_slug))}, {north['lat']:.1f}°N) averages "
                f"{north['om']:.1f}% organic matter versus {south['om']:.1f}% in the "
                f"southernmost group ({data.grower_display(str(south_slug))}, "
                f"{south['lat']:.1f}°N). {ndvi_sentence} This is regional context, not a "
                "within-farm gradient."
            )
        else:
            geo_text = (
                "Latitude coordinates are unavailable for this scope, so north–south "
                "position cannot be compared."
            )
    else:
        ordered = scope.assign(_lat=lat).dropna(subset=["_lat"]).sort_values("_lat", ascending=False)
        half = max(1, len(ordered) // 2)
        north = ordered.iloc[:half]
        south = ordered.iloc[half:]
        if len(north) and len(south):
            if len(covered) == 0:
                ndvi_sentence = (
                    "Sentinel-2 NDVI does not cover these fields, so no north–south "
                    "vegetation pattern is inferred."
                )
            else:
                ndvi_sentence = (
                    f"Covered-field peak NDVI is "
                    f"{_ndvi_phrase(north['ndvi_peak_mean'], len(north))} in the north vs. "
                    f"{_ndvi_phrase(south['ndvi_peak_mean'], len(south))} in the south; "
                    "treat this as a scouting prompt, not a causal gradient."
                )
            geo_text = (
                f"Within this grower, the northern half of fields averages "
                f"{north['soil_om_pct'].mean():.1f}% organic matter versus "
                f"{south['soil_om_pct'].mean():.1f}% in the southern half. "
                + ndvi_sentence
            )
        else:
            geo_text = (
                "Too few fields with coordinates are in scope to compare north and south."
            )
    context.append(("Geography", geo_text))

    # Climate and coverage: use the selected season, but never impute NDVI.
    weather = _filtered_weather(data, scope, year)
    gstats = _grower_climate_stats(data, scope, year)
    label = _segment_label(data, year)
    if len(gstats) > 1:
        driest = gstats["precip_mm"].idxmin()
        hottest = gstats["hot_days"].idxmax()
        hot_scope = scope[scope["grower"] == hottest]
        hot_covered = int(
            (
                hot_scope["has_ndvi"].fillna(False)
                & hot_scope["ndvi_peak_mean"].notna()
            ).sum()
        )
        if str(driest) == str(hottest):
            weather_phrase = (
                f"{data.grower_display(str(driest))} is both driest "
                f"({gstats.loc[driest, 'precip_mm']:.0f} mm) and hottest "
                f"({gstats.loc[hottest, 'hot_days']:.1f} days ≥35°C)"
            )
        else:
            weather_phrase = (
                f"{data.grower_display(str(driest))} averages the least rainfall "
                f"({gstats.loc[driest, 'precip_mm']:.0f} mm) and "
                f"{data.grower_display(str(hottest))} the most heat-stress days "
                f"({gstats.loc[hottest, 'hot_days']:.1f} days ≥35°C)"
            )
        climate_text = (
            f"{label}: {weather_phrase}; Sentinel-2 covers {hot_covered} of "
            f"{len(hot_scope)} fields in that hottest group. Missing NDVI is not treated "
            "as poor crop health, and weather–vegetation links here are descriptive, not "
            "causal."
        )
    elif not weather.empty:
        row = weather[["precip_mm", "gdd", "hot_days", "dry_spell_max"]].mean()
        climate_text = (
            f"{label}: fields average {row['precip_mm']:.0f} mm precipitation, "
            f"{row['gdd']:,.0f} GDD and {row['hot_days']:.1f} days ≥35°C; Sentinel-2 "
            f"covers {len(covered)} of {n_fields} fields. Weather–vegetation links are "
            "not inferred for uncovered fields and are descriptive, not causal."
        )
    else:
        climate_text = (
            "No weather rows are available for the selected year and scope; climate "
            "context cannot be computed."
        )
    context.append(("Climate & coverage", climate_text))

    # Drainage and vegetation: only compare real NDVI-covered fields.
    if len(covered):
        by_drain = covered.assign(
            _ndvi=pd.to_numeric(covered["ndvi_peak_mean"], errors="coerce")
        ).dropna(subset=["_ndvi"])
        groups = (
            by_drain.groupby("drainage_class", as_index=True)
            .agg(n=("field_id", "count"), ndvi=("_ndvi", "mean"))
            .sort_values(["n", "ndvi"], ascending=[False, False])
        )
        if len(groups) >= 2:
            parts = [
                f"{str(cls).lower()} fields average {row['ndvi']:.2f} (n={int(row['n'])})"
                for cls, row in groups.head(3).iterrows()
            ]
            drain_text = (
                f"Among {int(groups['n'].sum())} fields with real Sentinel-2 NDVI, "
                + "; ".join(parts)
                + ". Drainage class aligns with grower/state in this runtime and the "
                "NDVI sample is small, so read this as a scouting prompt rather than a "
                "vegetation response to drainage alone."
            )
        else:
            cls = groups.index[0] if len(groups) else "one class"
            drain_text = (
                f"All {len(covered)} NDVI-covered fields are in one drainage class "
                f"({str(cls).lower()}), so this scope cannot isolate a drainage–vegetation "
                "contrast. Drainage remains a soil constraint and scouting prompt."
            )
    else:
        drain_text = (
            f"No fields in this scope have Sentinel-2 NDVI, so a drainage–vegetation "
            "pattern cannot be interpreted. Missing NDVI is shown as unavailable, never "
            "as poor crop health."
        )
    context.append(("Drainage & vegetation", drain_text))
    return context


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


def _is_true(value: Any) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    return bool(value)


def build_map_insight(data: Any, fields_scope: pd.DataFrame, metric: str) -> dict[str, str]:
    cfg = MAP_METRICS[metric]
    values = fields_scope[metric].astype(float)
    min_row = fields_scope.loc[values.idxmin()]
    max_row = fields_scope.loc[values.idxmax()]
    if metric == "mixed_field_score":
        zone = fields_scope[fields_scope["sampling_design_code"].astype(str) == "zone"]
        simple = fields_scope[fields_scope["sampling_design_code"].astype(str) == "simple"]
        partial = fields_scope[fields_scope["sampling_partial"].map(_is_true)]
        three = fields_scope[pd.to_numeric(fields_scope["sampling_zones"], errors="coerce") >= 3]
        text = (
            f"Mean mixed-field score {values.mean():.1f} (range "
            f"{format_metric_value(metric, min_row[metric])} on {min_row['field_id']} to "
            f"{format_metric_value(metric, max_row[metric])} on {max_row['field_id']}). "
            f"{len(zone)} of {len(fields_scope)} fields are at or above the fixed "
            f"score ≥60 split and assigned zone sampling "
            f"({len(three)} get 3 zones, {len(zone) - len(three)} get 2 zones); "
            f"{len(simple)} get one simple composite sample. "
            f"{len(partial)} field(s) are soil-only partial scores because NDVI is "
            f"unavailable. Sampling design is separate from sampling urgency. "
            f"{cfg['story']}"
        )
    elif metric == "crop_diversity":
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
            partial = _is_true(getattr(row, "sampling_partial", False))
            design = str(getattr(row, "sampling_design", "") or "")
            design_detail = str(getattr(row, "sampling_design_detail", "") or design)
            priority = str(getattr(row, "sampling_priority", "") or "")
            zones = getattr(row, "sampling_zones", None)
            extra = ""
            if metric == "mixed_field_score" or design:
                extra = (
                    f"Sampling design: <b>{design_detail}</b>"
                    + (f" · {zones} zone(s)" if pd.notna(zones) else "")
                    + f"<br>Sampling priority: {priority} · "
                    f"Soil mix {float(getattr(row, 'soil_mix_score', float('nan'))):.1f}"
                )
                crop_mix = getattr(row, "crop_health_mix_score", float("nan"))
                if _is_true(getattr(row, "has_ndvi", False)) and pd.notna(crop_mix):
                    extra += f" · Crop-health mix {float(crop_mix):.1f}"
                else:
                    extra += " · Crop-health mix unavailable (no NDVI)"
                if partial:
                    extra += (
                        "<br><b>Partial — soil only; NDVI unavailable.</b>"
                    )
                extra += "<br>"
            hover_texts.append(
                f"<b>{row.field_id}</b> · {row.grower_name}<br>"
                f"{row.county} County, {row.state} · {row.area_acres:,.0f} ac<br>"
                f"{cfg['label']}: <b>{format_metric_value(metric, getattr(row, metric))}</b><br>"
                f"{extra}"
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
                showlegend=False,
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
        if metric == "mixed_field_score":
            for design_code, design_name, symbol, color in [
                ("zone", "Zone sampling (2–3 zones)", "circle", "#1b3829"),
                ("simple", "Simple composite sample", "square", "#a96d16"),
            ]:
                design_sub = sub[
                    sub["sampling_design_code"].astype(str) == design_code
                ]
                if design_sub.empty:
                    continue
                fig.add_trace(
                    go.Scattergeo(
                        lon=design_sub["centroid_lon"].tolist(),
                        lat=design_sub["centroid_lat"].tolist(),
                        mode="markers",
                        name=design_name,
                        legendgroup=design_code,
                        showlegend=col_index == 1,
                        marker=dict(
                            size=8,
                            symbol=symbol,
                            color=color,
                            line=dict(width=1.4, color="#ffffff"),
                        ),
                        hoverinfo="skip",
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
        showlegend=metric == "mixed_field_score",
        margin=dict(l=8, r=88, t=52 if metric == "mixed_field_score" else 44, b=6),
    )
    if metric == "mixed_field_score":
        fig.update_layout(
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.0,
                xanchor="left",
                x=0.0,
                bgcolor="rgba(255,255,255,0.82)",
                font=dict(size=10.5),
                itemsizing="constant",
            )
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


# ---------------------------------------------------------------------------
# sampling plan and spray-window figures
# ---------------------------------------------------------------------------
def build_sampling_insight(data: Any, fields_scope: pd.DataFrame) -> dict[str, Any]:
    n_fields = int(len(fields_scope))
    zone = fields_scope[fields_scope["sampling_design_code"].astype(str) == "zone"]
    simple = fields_scope[fields_scope["sampling_design_code"].astype(str) == "simple"]
    three = fields_scope[pd.to_numeric(fields_scope["sampling_zones"], errors="coerce") >= 3]
    partial = fields_scope[fields_scope["sampling_partial"].map(_is_true)]
    high = fields_scope[fields_scope["sampling_priority"].astype(str) == "High"]
    watch = fields_scope[pd.to_numeric(fields_scope["watch_flag_count"], errors="coerce").fillna(0) > 0]
    score_mean = float(pd.to_numeric(fields_scope["mixed_field_score"], errors="coerce").mean())
    stats = [
        ("Mean mixed score", fmt_num(score_mean, 1)),
        ("Zone sampling", f"{len(zone)} of {n_fields}"),
        ("Simple sample", f"{len(simple)} of {n_fields}"),
        ("Partial soil-only", f"{len(partial)} of {n_fields}"),
        ("High priority", f"{len(high)} of {n_fields}"),
        ("Watchlist fields", f"{len(watch)} of {n_fields}"),
    ]
    top_zone = fields_scope.sort_values("mixed_field_score", ascending=False).head(3)
    top_text = ", ".join(
        f"{row.field_id} ({row.mixed_field_score:.0f})"
        for row in top_zone.itertuples()
    )
    text = (
        f"Using the fixed absolute score threshold of 60, {len(zone)} of {n_fields} fields "
        f"are assigned zone sampling ({len(three)} with 3 zones at score ≥80; "
        f"{len(zone) - len(three)} with 2 zones at 60–79) and {len(simple)} get one simple "
        f"composite sample. Highest mixed-field scores: {top_text}. "
        f"{len(partial)} field(s) are scored soil-only because Sentinel-2 NDVI is "
        "unavailable and are labelled partial. Sampling design is separate from sampling "
        "urgency: High/Medium/Routine priority comes from soil check-in flags, not from "
        "the design threshold."
    )
    return {"stats": stats, "text": text}


def build_sampling_figure(data: Any, fields_scope: pd.DataFrame) -> go.Figure:
    if fields_scope.empty:
        return _empty_figure("No fields available for sampling scoring")
    df = fields_scope.copy()
    df["_sort"] = df["field_id"].map(_natural_key)
    df = df.sort_values(["mixed_field_score", "_sort"], ascending=[True, True]).reset_index(drop=True)
    labels = df["field_id"].astype(str).tolist()
    partial = df["sampling_partial"].map(_is_true).to_numpy()
    soil_mix = pd.to_numeric(df["soil_mix_score"], errors="coerce").to_numpy(dtype=float)
    crop_mix = pd.to_numeric(df["crop_health_mix_score"], errors="coerce").to_numpy(dtype=float)
    mixed = pd.to_numeric(df["mixed_field_score"], errors="coerce").to_numpy(dtype=float)
    covered_soil = np.where(partial, 0.0, soil_mix * 0.60)
    partial_soil = np.where(partial, soil_mix, np.nan)
    crop_part = np.where(partial, np.nan, crop_mix * 0.40)
    design = df["sampling_design_detail"].astype(str).tolist()
    priority = df["sampling_priority"].astype(str).tolist()
    flags = pd.to_numeric(df["watch_flag_count"], errors="coerce").fillna(0).astype(int).tolist()
    evidence = df["sampling_evidence"].astype(str).tolist()
    custom = [
        [
            str(df.loc[i, "grower_name"]),
            round(float(soil_mix[i]), 1) if math.isfinite(soil_mix[i]) else None,
            round(float(crop_mix[i]), 1) if math.isfinite(crop_mix[i]) else "Unavailable",
            round(float(mixed[i]), 1) if math.isfinite(mixed[i]) else None,
            design[i],
            priority[i],
            int(flags[i]),
            evidence[i],
        ]
        for i in range(len(df))
    ]
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=labels,
            x=covered_soil,
            orientation="h",
            name="Soil mix contribution (NDVI covered, 60% weight)",
            marker=dict(color="#264f38", line=dict(width=0)),
            customdata=custom,
            hovertemplate=(
                "<b>%{y}</b> · %{customdata[0]}<br>"
                "Mixed-field score: <b>%{customdata[3]}</b><br>"
                "Soil mix: %{customdata[1]} · Crop-health mix: %{customdata[2]}<br>"
                "Design: %{customdata[4]}<br>"
                "Sampling priority: %{customdata[5]} · Watch flags: %{customdata[6]}<br>"
                "Evidence: %{customdata[7]}<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Bar(
            y=labels,
            x=partial_soil,
            orientation="h",
            name="Soil-only score — Partial, NDVI unavailable",
            marker=dict(
                color="#c58b2b",
                line=dict(width=0),
                pattern=dict(shape="/", fgcolor="rgba(255,255,255,0.55)", size=6),
            ),
            customdata=custom,
            hovertemplate=(
                "<b>%{y}</b> · %{customdata[0]}<br>"
                "Mixed-field score (soil-only): <b>%{customdata[3]}</b><br>"
                "Soil mix: %{customdata[1]} · Crop-health mix: unavailable (no NDVI)<br>"
                "Design: %{customdata[4]}<br>"
                "Sampling priority: %{customdata[5]} · Watch flags: %{customdata[6]}<br>"
                "Evidence: %{customdata[7]}<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Bar(
            y=labels,
            x=crop_part,
            orientation="h",
            name="Crop-health mix contribution (NDVI, 40% weight)",
            marker=dict(color="#2c6e8f", line=dict(width=0)),
            customdata=custom,
            hovertemplate=(
                "<b>%{y}</b> · %{customdata[0]}<br>"
                "Mixed-field score: <b>%{customdata[3]}</b><br>"
                "Soil mix: %{customdata[1]} · Crop-health mix: %{customdata[2]}<br>"
                "Design: %{customdata[4]}<br>"
                "Sampling priority: %{customdata[5]} · Watch flags: %{customdata[6]}<br>"
                "Evidence: %{customdata[7]}<extra></extra>"
            ),
        )
    )
    n = len(labels)
    fig.add_vline(x=60, line_width=1.4, line_dash="dash", line_color="#9e3d2c")
    fig.add_vline(x=80, line_width=1.1, line_dash="dot", line_color="#7a8a7c")
    fig.add_annotation(
        x=60,
        y=1.015,
        yref="paper",
        text="60 = zone sampling split",
        showarrow=False,
        font=dict(size=9.5, color="#8d3a27", family=PLOT_FONT),
        xanchor="left",
    )
    fig.add_annotation(
        x=80,
        y=1.015,
        yref="paper",
        text="80 = 3 zones",
        showarrow=False,
        font=dict(size=9.5, color="#5f7064", family=PLOT_FONT),
        xanchor="left",
    )
    _apply_base_layout(
        fig,
        height=max(390, 130 + 27 * n),
        margin=dict(l=78, r=24, t=58, b=52),
    )
    fig.update_layout(barmode="stack", legend=dict(orientation="h", y=1.08, x=0.0, xanchor="left"))
    _style_cartesian(fig, xgrid=True, ygrid=False)
    fig.update_xaxes(title_text="Mixed-field sampling score (0–100)", range=[0, max(100, float(np.nanmax(mixed)) + 5)])
    fig.update_yaxes(autorange="reversed", tickfont=dict(size=10 if n > 18 else 11))
    return fig


def build_sampling_records(fields_scope: pd.DataFrame) -> list[dict[str, Any]]:
    df = fields_scope.copy()
    df["_sort"] = df["field_id"].map(_natural_key)
    df = df.sort_values(["mixed_field_score", "_sort"], ascending=[False, True])
    records: list[dict[str, Any]] = []
    for row in df.itertuples():
        partial = _is_true(getattr(row, "sampling_partial", False))
        crop_mix = getattr(row, "crop_health_mix_score", float("nan"))
        flags = []
        if _is_true(getattr(row, "flag_low_crop_health", False)):
            flags.append("Low crop health")
        if _is_true(getattr(row, "flag_poor_drainage", False)):
            flags.append("Poor drainage")
        if _is_true(getattr(row, "flag_low_organic_matter", False)):
            flags.append("Low OM")
        if _is_true(getattr(row, "flag_low_soil_health", False)):
            flags.append("Low Soil Health Score")
        records.append(
            {
                "grower_name": str(row.grower_name),
                "field_id": str(row.field_id),
                "mixed_field_score": _none_if_nan(row.mixed_field_score),
                "soil_mix_score": _none_if_nan(row.soil_mix_score),
                "crop_health_mix_score": (
                    None if partial or pd.isna(crop_mix) else _none_if_nan(crop_mix)
                ),
                "sampling_design_detail": str(row.sampling_design_detail),
                "sampling_zones": int(row.sampling_zones) if pd.notna(row.sampling_zones) else None,
                "sampling_evidence": (
                    "Partial — soil only; NDVI unavailable."
                    if partial
                    else str(row.sampling_evidence)
                ),
                "sampling_priority": str(row.sampling_priority),
                "watch_flags": ", ".join(flags) if flags else "None",
                "watch_flag_count": int(row.watch_flag_count) if pd.notna(row.watch_flag_count) else 0,
            }
        )
    return records


def _scope_spray(data: Any, fields_scope: pd.DataFrame, year: Any) -> pd.DataFrame:
    spray = getattr(data, "spray_monthly", None)
    if spray is None or spray.empty:
        return pd.DataFrame()
    slugs = set(fields_scope["grower"].astype(str))
    sub = spray[spray["grower"].astype(str).isin(slugs)].copy()
    if year not in (None, "", "all"):
        try:
            sub = sub[sub["year"].astype(int) == int(year)].copy()
        except (TypeError, ValueError):
            pass
    return sub


def build_spray_insight(data: Any, fields_scope: pd.DataFrame, year: Any) -> dict[str, Any]:
    spray = _scope_spray(data, fields_scope, year)
    label = _segment_label(data, year)
    watch = fields_scope[
        pd.to_numeric(fields_scope["watch_flag_count"], errors="coerce").fillna(0) > 0
    ]
    if spray.empty:
        return {
            "stats": [
                ("Spray window", "No data"),
                ("Best month", "—"),
                ("Watchlist fields", f"{len(watch)} of {len(fields_scope)}"),
            ],
            "text": "No spray-day weather data are available for the selected fields.",
        }
    season_by_farm_year = spray.groupby(["grower", "farm", "year"], as_index=False)["spray_days"].sum()
    grower_means = (
        season_by_farm_year.groupby("grower", as_index=False)["spray_days"].mean()
        .sort_values("spray_days", ascending=False)
    )
    month_means = spray.groupby(["grower", "month"], as_index=False)["spray_days"].mean()
    best_row = month_means.loc[month_means["spray_days"].idxmax()]
    month_names = {4: "April", 5: "May", 6: "June", 7: "July", 8: "August", 9: "September", 10: "October"}
    best_label = f"{month_names.get(int(best_row['month']), int(best_row['month']))} ({best_row['spray_days']:.1f}/mo)"
    scope_mean = float(season_by_farm_year["spray_days"].mean())
    top_grower = str(grower_means.iloc[0]["grower"])
    top_days = float(grower_means.iloc[0]["spray_days"])
    least_grower = str(grower_means.iloc[-1]["grower"])
    least_days = float(grower_means.iloc[-1]["spray_days"])
    watch_by_grower = watch.groupby("grower").size() if not watch.empty else pd.Series(dtype=int)
    most_watch_slug = str(watch_by_grower.idxmax()) if not watch_by_grower.empty else ""
    most_watch_count = int(watch_by_grower.max()) if not watch_by_grower.empty else 0
    stats = [
        ("Mean suitable days", f"{scope_mean:.1f} / season"),
        ("Widest window", f"{data.grower_short(data.grower_display(top_grower))} {top_days:.1f}"),
        ("Watchlist fields", f"{len(watch)} of {len(fields_scope)}"),
    ]
    if len(grower_means) > 1 and most_watch_slug:
        comparison = (
            f"{data.grower_display(top_grower)} averages the most weather-suitable spray "
            f"days ({top_days:.1f}) followed by "
            f"{data.grower_display(least_grower)} at {least_days:.1f}; "
            f"{data.grower_display(most_watch_slug)} carries the most watchlist fields "
            f"({most_watch_count} of {len(fields_scope[fields_scope['grower'] == most_watch_slug])})."
        )
    else:
        comparison = (
            f"Fields in scope average {scope_mean:.1f} weather-suitable spray days per "
            f"Apr–Oct season with {len(watch)} watchlist fields."
        )
    text = (
        f"{label} ({min(data.years)}–{max(data.years)} baseline): {comparison} "
        f"The best month is {best_label}. These are farm-average, gridded-weather screening "
        "counts at field centroids, not field trafficability or product-label windows; "
        "comparing suitable days with stressed/watchlist fields is screening, not causal."
    )
    return {"stats": stats, "text": text}


def build_spray_figure(data: Any, fields_scope: pd.DataFrame, year: Any) -> go.Figure:
    spray = _scope_spray(data, fields_scope, year)
    if spray.empty:
        return _empty_figure("No spray-day weather data for the selected fields")
    present = [g for g in data.grower_order if g in set(spray["grower"].astype(str))]
    fig = make_subplots(
        rows=2,
        cols=1,
        vertical_spacing=0.20,
        row_heights=[0.56, 0.44],
        subplot_titles=[
            "Monthly weather-suitable spray days (Apr–Oct, farm-average weather)",
            "Watchlist / stressed fields by check-in flag",
        ],
    )
    month_names = {4: "Apr", 5: "May", 6: "Jun", 7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct"}
    months = [4, 5, 6, 7, 8, 9, 10]
    for slug in present:
        sub = spray[spray["grower"].astype(str) == slug]
        by_month = sub.groupby("month", as_index=False).agg(
            spray_days=("spray_days", "mean"),
            share=("suitable_share_pct", "mean"),
            total_days=("total_days", "mean"),
        )
        by_month = by_month.set_index("month").reindex(months).reset_index()
        color = grower_color(slug, data.grower_order)
        name = data.grower_display(slug)
        fig.add_trace(
            go.Bar(
                x=[month_names[m] for m in months],
                y=by_month["spray_days"],
                name=name,
                legendgroup=slug,
                marker=dict(color=color, line=dict(width=0)),
                customdata=np.stack(
                    [by_month["share"].fillna(0), by_month["total_days"].fillna(0)], axis=-1
                ),
                hovertemplate=(
                    f"<b>{name}</b> · %{{x}}<br>"
                    "Suitable days: %{y:.1f}<br>"
                    "Share of month: %{customdata[0]:.1f}% of %{customdata[1]:.0f} days<extra></extra>"
                ),
            ),
            row=1,
            col=1,
        )
    flag_defs = [
        ("flag_low_crop_health", "Low crop health (NDVI)", "#9e3d2c"),
        ("flag_poor_drainage", "Poor drainage", "#2c6e8f"),
        ("flag_low_organic_matter", "Low organic matter", "#c58b2b"),
        ("flag_low_soil_health", "Low Soil Health Score", "#7b5b8f"),
    ]
    grower_labels = [data.grower_short(data.grower_display(slug)) for slug in present]
    for key, label, color in flag_defs:
        counts = []
        for slug in present:
            sub = fields_scope[fields_scope["grower"].astype(str) == slug]
            counts.append(int(sub[key].map(_is_true).sum()) if key in sub.columns else 0)
        fig.add_trace(
            go.Bar(
                y=grower_labels,
                x=counts,
                orientation="h",
                name=label,
                legendgroup="flags",
                showlegend=True,
                marker=dict(color=color, line=dict(width=0)),
                hovertemplate=f"<b>%{{y}}</b><br>{label}: %{{x}} fields<extra></extra>",
            ),
            row=2,
            col=1,
        )
    total_watch = int(
        (pd.to_numeric(fields_scope["watch_flag_count"], errors="coerce").fillna(0) > 0).sum()
    )
    fig.add_annotation(
        x=1.0,
        y=0.02,
        xref="paper",
        yref="paper",
        xanchor="right",
        yanchor="bottom",
        text=f"{total_watch} of {len(fields_scope)} fields on the watchlist (flags can overlap)",
        showarrow=False,
        font=dict(size=9.5, color=MUTED, family=PLOT_FONT),
    )
    _apply_base_layout(
        fig,
        height=590,
        margin=dict(l=78, r=28, t=66, b=46),
    )
    fig.update_layout(barmode="stack", legend=dict(orientation="h", y=1.06, x=0.0, xanchor="left", font=dict(size=9.8)))
    _style_cartesian(fig)
    fig.update_yaxes(title_text="Suitable days", row=1, col=1, rangemode="tozero")
    fig.update_xaxes(title_text="Apr–Oct month", row=1, col=1)
    fig.update_xaxes(title_text="Fields with flag", row=2, col=1, rangemode="tozero")
    fig.update_yaxes(autorange="reversed", row=2, col=1)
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
