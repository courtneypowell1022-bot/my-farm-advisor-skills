"""Dash application for the grower-level Row Crop Intelligence dashboard.

The app loads only precomputed runtime artifacts (never raw pipeline inputs) and
exposes one shared grower/year filter across every section. It can be started
from the skill CLI with ``--serve``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from dash import Dash, Input, Output, dash_table, dcc, html

from dashboard_charts import (
    MAP_METRICS,
    build_actions,
    build_climate_insight,
    build_climate_snapshot_figure,
    build_climate_trend_figure,
    build_crop_mix_figure,
    build_findings,
    build_map_figure,
    build_map_insight,
    build_ndvi_figure,
    build_ndvi_insight,
    build_soil_component_figure,
    build_soil_scatter_figure,
    build_table_records,
    compute_kpis,
    grower_short as format_grower_short,
)
from dashboard_components import (
    action_list,
    caveat_items,
    climate_insight_card,
    climate_methods,
    code_block,
    finding_list,
    kpi_grid,
    mini_stat_grid,
    ndvi_insight_card,
    section_header,
    soil_detail_card,
    soil_explainer_card,
    soil_formula_card,
    source_cards,
)

REQUIRED_ARTIFACTS = {
    "field_summary.csv": "fields",
    "soil_health.csv": "soil",
    "weather_field_year.csv": "weather",
    "crop_mix.csv": "crop_mix",
    "ndvi_year.csv": "ndvi_year",
    "ndvi_timeseries.csv": "ndvi_timeseries",
}


@dataclass
class DashboardData:
    artifact_dir: Path
    manifest: dict[str, Any]
    fields: pd.DataFrame
    soil: pd.DataFrame
    weather: pd.DataFrame
    crop_mix: pd.DataFrame
    ndvi_year: pd.DataFrame
    ndvi_timeseries: pd.DataFrame
    boundaries: dict[str, Any]

    @classmethod
    def load(cls, artifact_dir: str | Path) -> "DashboardData":
        path = Path(artifact_dir).expanduser().resolve()
        if not (path / "manifest.json").exists():
            raise FileNotFoundError(f"missing dashboard manifest under {path}")
        for filename in REQUIRED_ARTIFACTS:
            if not (path / filename).exists():
                raise FileNotFoundError(f"missing dashboard artifact: {path / filename}")
        if not (path / "boundaries.geojson").exists():
            raise FileNotFoundError(f"missing dashboard artifact: {path / 'boundaries.geojson'}")
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        frames = {
            attr: pd.read_csv(path / filename)
            for filename, attr in REQUIRED_ARTIFACTS.items()
        }
        return cls(
            artifact_dir=path,
            manifest=manifest,
            boundaries=json.loads((path / "boundaries.geojson").read_text(encoding="utf-8")),
            **frames,
        )

    @property
    def grower_order(self) -> list[str]:
        return [str(g["slug"]) for g in self.manifest["scope"]["growers"]]

    @property
    def years(self) -> list[int]:
        return [int(y) for y in self.manifest["years"]["weather"]]

    @property
    def cdl_years(self) -> list[int]:
        return [int(y) for y in self.manifest["years"]["cdl"]]

    def grower_meta(self, slug: str) -> dict[str, Any]:
        for grower in self.manifest["scope"]["growers"]:
            if str(grower["slug"]) == str(slug):
                return grower
        return {"slug": slug, "display_name": slug}

    def grower_display(self, slug: str) -> str:
        return str(self.grower_meta(slug).get("display_name") or slug)

    def grower_short(self, display_name: str) -> str:
        return format_grower_short(display_name)


def filter_view(
    data: DashboardData, grower_value: Any, year_value: Any
) -> tuple[pd.DataFrame, Any]:
    fields_scope = data.fields.copy()
    grower = str(grower_value) if grower_value not in (None, "") else "all"
    if grower not in ("all", "*") and grower in set(data.fields["grower"]):
        fields_scope = fields_scope[fields_scope["grower"] == grower].copy()
    if year_value in (None, "", "all"):
        year: Any = "all"
    else:
        try:
            year = int(year_value)
        except (TypeError, ValueError):
            year = "all"
    return fields_scope, year


def map_insight_children(data: DashboardData, fields_scope: pd.DataFrame, metric: str) -> list[Any]:
    insight = build_map_insight(data, fields_scope, metric)
    return [html.Strong(f"{insight['label']}: "), insight["text"]]


def _figure_height(figure: Any) -> int:
    try:
        height = figure.layout.height
        return int(height) if height else 420
    except (TypeError, ValueError):
        return 420


def _graph_style(figure: Any) -> dict[str, str]:
    return {"height": f"{_figure_height(figure)}px", "width": "100%"}


def _graph(id: str, figure: Any, config: dict[str, Any] | None = None) -> dcc.Graph:
    """Create a Graph with an explicit height.

    Dash's responsive mode sets ``height: 100%`` on the graph wrapper; inside a
    CSS-grid card that resolves to the browser's minimum plot height. Setting a
    pixel height from the figure layout keeps charts from collapsing in grids.
    """
    merged_config = {"displayModeBar": False, "responsive": True}
    if config:
        merged_config.update(config)
    return dcc.Graph(
        id=id,
        figure=figure,
        style=_graph_style(figure),
        config=merged_config,
    )


def _table_columns() -> list[dict[str, Any]]:
    return [
        {"name": "Grower", "id": "grower_name"},
        {"name": "Field", "id": "field_id"},
        {"name": "State", "id": "state"},
        {"name": "Acres", "id": "area_acres", "type": "numeric", "format": {"specifier": ",.0f"}},
        {"name": "2023 CDL crop", "id": "latest_cdl_crop"},
        {"name": "Soil score", "id": "soil_health_score", "type": "numeric", "format": {"specifier": ".1f"}},
        {"name": "Constraint", "id": "soil_constraint"},
        {"name": "OM %", "id": "soil_om_pct", "type": "numeric", "format": {"specifier": ".1f"}},
        {"name": "pH", "id": "soil_ph", "type": "numeric", "format": {"specifier": ".2f"}},
        {"name": "CEC", "id": "soil_cec", "type": "numeric", "format": {"specifier": ".1f"}},
        {"name": "AWC in", "id": "soil_awc_in", "type": "numeric", "format": {"specifier": ".1f"}},
        {"name": "Drainage", "id": "drainage_class"},
        {"name": "Rotation", "id": "rotation_sequence"},
        {"name": "Precip mm", "id": "avg_precip_mm", "type": "numeric", "format": {"specifier": ",.0f"}},
        {"name": "GDD", "id": "avg_gdd", "type": "numeric", "format": {"specifier": ",.0f"}},
        {"name": "Days ≥35°C", "id": "avg_hot_days", "type": "numeric", "format": {"specifier": ".1f"}},
        {"name": "Peak NDVI", "id": "ndvi_peak_mean", "type": "numeric", "format": {"specifier": ".2f"}},
    ]


def _layout(data: DashboardData) -> html.Div:
    manifest = data.manifest
    scope = manifest["scope"]
    coverage = manifest["coverage"]
    params = manifest["parameters"]
    weights = params["soil_weights"]
    generated = str(manifest.get("generated_at", ""))[:10] or "runtime build"
    grower_count = int(scope["grower_count"])

    grower_options: list[dict[str, str]]
    if grower_count > 1:
        grower_options = [{"label": "All growers in this build", "value": "all"}]
        grower_options.extend(
            {"label": data.grower_display(slug), "value": slug} for slug in data.grower_order
        )
    else:
        grower_options = [
            {
                "label": f"{scope['label']} — all fields",
                "value": "all",
            }
        ]
    year_options = [{"label": "5-year average", "value": "all"}] + [
        {"label": f"{year} growing season", "value": str(year)} for year in data.years
    ]

    fields0, year0 = filter_view(data, "all", "all")
    cards0, note0 = compute_kpis(data, fields0, year0)
    findings0 = build_findings(data, fields0, year0)
    actions0 = build_actions(data, fields0, year0)
    climate0 = build_climate_insight(data, fields0, year0)
    ndvi0 = build_ndvi_insight(data, fields0)
    lowest0 = fields0.loc[fields0["soil_health_score"].idxmin()]
    lowest_dict = {
        "field_id": str(lowest0["field_id"]),
        "soil_health_score": float(lowest0["soil_health_score"]),
        "county": str(lowest0["county"]),
        "state": str(lowest0["state"]),
        "area_acres": float(lowest0["area_acres"]),
        "soil_constraint": str(lowest0["soil_constraint"]),
        "drainage_class": str(lowest0["drainage_class"]),
        "rotation_sequence": str(lowest0["rotation_sequence"]),
        "soil_om_pct": float(lowest0["soil_om_pct"]),
        "soil_ph": float(lowest0["soil_ph"]),
        "soil_cec": float(lowest0["soil_cec"]),
        "soil_awc_in": float(lowest0["soil_awc_in"]),
        "dominant_soil": str(lowest0["dominant_soil"]),
        "latest_cdl_crop": str(lowest0["latest_cdl_crop"]),
    }
    default_map_metric = "soil_health_score"

    return html.Div(
        [
            html.Header(
                [
                    html.Div(
                        [
                            html.Span(className="brand-mark"),
                            html.Span("My Farm Advisor", className="brand-text"),
                            html.Span(" · Grower intelligence", className="brand-sub"),
                        ],
                        className="brand-wrap",
                    ),
                    html.Nav(
                        [
                            html.A("Overview", href="#overview"),
                            html.A("Soil", href="#soil"),
                            html.A("Field map", href="#map"),
                            html.A("Climate", href="#climate"),
                            html.A("Crop health", href="#ndvi"),
                            html.A("Explorer", href="#explorer"),
                            html.A("Methods", href="#methods"),
                        ],
                        className="nav-links",
                    ),
                ],
                className="topbar",
            ),
            html.Section(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.P(
                                        "Grower-level decision support · built from the approved data runtime",
                                        className="eyebrow",
                                    ),
                                    html.H1("Row Crop Intelligence Dashboard"),
                                    html.P(
                                        "One view of soil constraints, field geography, seasonal climate, "
                                        "rotation diversity and available Sentinel-2 crop health for every "
                                        "field a grower manages. Every number traces back to cached public "
                                        "data layers and a documented, repeatable build.",
                                        className="hero-sub",
                                    ),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [html.Span("Scope"), html.Strong(scope["label"])]
                                    ),
                                    html.Div(
                                        [html.Span("Fields"), html.Strong(f"{scope['field_count']}")]
                                    ),
                                    html.Div(
                                        [html.Span("Acres"), html.Strong(f"{scope['total_acres']:,.1f}")]
                                    ),
                                    html.Div(
                                        [html.Span("Runtime build"), html.Strong(generated)]
                                    ),
                                ],
                                className="hero-meta",
                            ),
                        ],
                        className="hero-inner",
                    )
                ],
                className="hero",
            ),
            html.Main(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.Label("Grower / operation", htmlFor="scope-grower"),
                                    dcc.Dropdown(
                                        id="scope-grower",
                                        options=grower_options,
                                        value="all",
                                        clearable=False,
                                        searchable=False,
                                    ),
                                ],
                                className="filter-control",
                            ),
                            html.Div(
                                [
                                    html.Label("Weather year", htmlFor="scope-year"),
                                    dcc.Dropdown(
                                        id="scope-year",
                                        options=year_options,
                                        value="all",
                                        clearable=False,
                                        searchable=False,
                                    ),
                                ],
                                className="filter-control",
                            ),
                            html.Div(
                                [
                                    html.Strong("One filter bar, every section"),
                                    "Selecting a grower includes all fields on all of that "
                                    "grower's farms. Weather and heat cards follow the selected "
                                    "growing season; soil, rotation and NDVI use all available "
                                    "history in scope.",
                                ],
                                className="filter-note",
                            ),
                        ],
                        className="filter-bar",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Overview",
                                "What the operation looks like at a glance",
                                "Headline indicators combine field geography, SSURGO soil screening, "
                                "NASA POWER growing-season climate, CDL rotation history and available "
                                "Sentinel-2 NDVI. Cards update with the grower and year filters.",
                            ),
                            html.Div(kpi_grid(cards0), id="kpi-grid", className="kpi-grid"),
                            html.Div(note0, id="scope-note", className="scope-note"),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.H3("What the data says", className="card-heading"),
                                            html.P(
                                                "Plain-language findings generated from the current "
                                                "filtered fields—no hard-coded field names.",
                                                className="card-kicker",
                                            ),
                                            html.Ol(finding_list(findings0), id="findings-list", className="insight-list"),
                                        ],
                                        className="card",
                                    ),
                                    html.Div(
                                        [
                                            html.H3("Recommended next steps", className="card-heading"),
                                            html.P(
                                                "Decision-support prompts tied to the limiting soil "
                                                "constraint, rotation pattern, climate exposure and "
                                                "coverage gap in the current view.",
                                                className="card-kicker",
                                            ),
                                            html.Ol(action_list(actions0), id="actions-list", className="insight-list"),
                                        ],
                                        className="card",
                                    ),
                                ],
                                className="chart-grid two-col",
                            ),
                        ],
                        id="overview",
                        className="section",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Soil & sustainability · SSURGO + CDL",
                                "Soil health ranking, constraints and crop diversity",
                                "The Soil Health Score is a fixed-band 0–100 screening index. "
                                "Rankings show which fields deserve a soil test first; the "
                                "rotation chart shows where continuous corn reduces crop diversity "
                                "across 2019–2023 CDL history.",
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.H3("Soil Health Score by field and component", className="card-heading"),
                                            html.P(
                                                "Stacked bars sum to the 0–100 score. Hover to see the "
                                                "raw SSURGO value behind each weighted contribution.",
                                                className="card-kicker",
                                            ),
                                            _graph(
                                                id="soil-figure",
                                                figure=build_soil_component_figure(data, fields0),
                                                config={"displayModeBar": False, "responsive": True},
                                            ),
                                            html.P(
                                                "Fields are ordered highest to lowest score; the field ID is "
                                                "followed by its total score in parentheses.",
                                                className="chart-caption",
                                            ),
                                        ],
                                        className="card flush",
                                    ),
                                    html.Div(
                                        [
                                            html.H3("Organic matter vs. CEC, sized by water capacity", className="card-heading"),
                                            html.P(
                                                "Color = grower · bubble area = available water capacity. "
                                                "Higher organic matter and CEC generally support greater "
                                                "nutrient and water holding capacity.",
                                                className="card-kicker",
                                            ),
                                            _graph(
                                                id="soil-scatter-figure",
                                                figure=build_soil_scatter_figure(data, fields0),
                                                config={"displayModeBar": False, "responsive": True},
                                            ),
                                        ],
                                        className="card flush",
                                    ),
                                ],
                                className="chart-grid wide-left",
                            ),
                            html.Div(
                                [
                                    soil_formula_card(manifest),
                                    html.Div(
                                        soil_detail_card(
                                            lowest_dict,
                                            data.grower_display(str(lowest0["grower"])),
                                        ),
                                        id="soil-detail",
                                        className="card",
                                    ),
                                ],
                                className="chart-grid two-col",
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.H3("Crop mix and rotation history", className="card-heading"),
                                            html.P(
                                                "Average share of CDL pixels by crop, 2019–2023. "
                                                "Continuous-corn fields show corn near 100%; most other "
                                                "fields alternate corn and soybeans.",
                                                className="card-kicker",
                                            ),
                                            _graph(
                                                id="crop-mix-figure",
                                                figure=build_crop_mix_figure(data, fields0),
                                                config={"displayModeBar": False, "responsive": True},
                                            ),
                                        ],
                                        className="card flush",
                                    ),
                                    soil_explainer_card(),
                                ],
                                className="chart-grid wide-left",
                            ),
                        ],
                        id="soil",
                        className="section",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Geospatial map",
                                "Where the fields are and which ones stand out",
                                "Field boundaries are drawn directly from the cached WGS84 boundary "
                                "layer on an Albers USA equal-area view. Each grower gets its own "
                                "panel, and all panels share one color scale and legend.",
                                html.Div(
                                    [
                                        html.Label("Map metric", htmlFor="map-metric"),
                                        dcc.Dropdown(
                                            id="map-metric",
                                            options=[
                                                {"label": cfg["label"], "value": key}
                                                for key, cfg in MAP_METRICS.items()
                                            ],
                                            value=default_map_metric,
                                            clearable=False,
                                            searchable=False,
                                        ),
                                    ]
                                ),
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        _graph(
                                            id="map-figure",
                                            figure=build_map_figure(data, fields0, default_map_metric),
                                            config={"displayModeBar": False, "responsive": True},
                                        ),
                                        className="card flush",
                                    ),
                                    html.Div(
                                        map_insight_children(data, fields0, default_map_metric),
                                        id="map-insight",
                                        className="insight-line",
                                    ),
                                    html.P(
                                        "Coordinate and legend treatment: boundaries are stored in "
                                        "WGS84 (EPSG:4326) and displayed in an Albers USA equal-area "
                                        "projected view, with each grower panel zoomed to its field "
                                        "cluster so field shapes and labels stay legible; county and "
                                        "state context is in the hover. The shared colorbar sits at the right; "
                                        "the same color ramp applies to every grower panel. Hover any "
                                        "field for county, acres, soil, rotation and climate context.",
                                        className="chart-caption",
                                    ),
                                ]
                            ),
                        ],
                        id="map",
                        className="section",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Weather & climate · NASA POWER",
                                "Seasonal water and heat exposure",
                                "Growing-season summaries run April 1–October 31. Annual lines compare "
                                "each grower's fields across all available seasons; the bubble chart "
                                "summarizes the selected year or multi-year average. Weather is also "
                                "linked to management through heat stress, rainfall timing and stored "
                                "soil water.",
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.H3("Season precipitation and heat-stress days by year", className="card-heading"),
                                            html.P(
                                                "Top: total Apr–Oct precipitation. Bottom: days with "
                                                "daily maximum ≥35°C. Each point is the mean of the "
                                                "grower's fields for that season.",
                                                className="card-kicker",
                                            ),
                                            _graph(
                                                id="climate-trend-figure",
                                                figure=build_climate_trend_figure(data, fields0, year0),
                                                config={"displayModeBar": False, "responsive": True},
                                            ),
                                        ],
                                        className="card flush",
                                    ),
                                    html.Div(
                                        [
                                            html.H3("Rainfall vs. growing degree days", className="card-heading"),
                                            html.P(
                                                "Each bubble is a grower; bubble size reflects days "
                                                "≥35°C. The selected year (or 5-year average) is set "
                                                "by the shared filter above.",
                                                className="card-kicker",
                                            ),
                                            _graph(
                                                id="climate-snapshot-figure",
                                                figure=build_climate_snapshot_figure(data, fields0, year0),
                                                config={"displayModeBar": False, "responsive": True},
                                            ),
                                        ],
                                        className="card flush",
                                    ),
                                ],
                                className="chart-grid two-col",
                            ),
                            html.Div(
                                [
                                    climate_insight_card(),
                                    climate_methods(),
                                ],
                                className="chart-grid two-col",
                            ),
                        ],
                        id="climate",
                        className="section",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Crop health · Sentinel-2 NDVI",
                                "Peak seasonal NDVI where real imagery exists",
                                f"Only {coverage['fields_with_ndvi']} of {scope['field_count']} fields "
                                "in this build have cached in-season Sentinel-2 scenes. The heatmap "
                                "shows peak and seasonal mean NDVI from those real scenes and leaves "
                                "uncovered fields out—there is no synthetic NDVI.",
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.H3("Peak NDVI by field and year", className="card-heading"),
                                            html.P(
                                                "Cell text = peak scene mean NDVI (Apr 1–Oct 31). "
                                                "Hover for seasonal mean, scene count and peak date.",
                                                className="card-kicker",
                                            ),
                                            _graph(
                                                id="ndvi-figure",
                                                figure=build_ndvi_figure(data, fields0),
                                                config={"displayModeBar": False, "responsive": True},
                                            ),
                                            html.P(
                                                "Blank cells would indicate no scene for that field-year; "
                                                "fields without any Sentinel-2 coverage are omitted rather "
                                                "than imputed.",
                                                className="chart-caption",
                                            ),
                                        ],
                                        className="card flush",
                                    ),
                                    ndvi_insight_card(),
                                ],
                                className="chart-grid wide-left",
                            ),
                        ],
                        id="ndvi",
                        className="section",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Field explorer",
                                "Sort, filter and inspect every field in scope",
                                "The table is the audit trail behind the charts: one row per field with "
                                "location, acres, latest CDL crop, SSURGO properties, rotation history, "
                                "multi-year weather means and available NDVI. Numeric columns are sortable "
                                "and filters apply to the current grower view.",
                            ),
                            html.Div(
                                dash_table.DataTable(
                                    id="field-table",
                                    columns=_table_columns(),
                                    data=build_table_records(fields0),
                                    sort_action="native",
                                    filter_action="native",
                                    page_size=12,
                                    style_table={"overflowX": "auto", "minWidth": "100%"},
                                    style_header={
                                        "backgroundColor": "#edf4ec",
                                        "color": "#2b4a37",
                                        "fontWeight": "700",
                                        "fontSize": "11px",
                                        "border": "1px solid #dbe3da",
                                        "textAlign": "left",
                                        "whiteSpace": "normal",
                                        "height": "auto",
                                    },
                                    style_cell={
                                        "fontFamily": "Inter, -apple-system, 'Segoe UI', sans-serif",
                                        "fontSize": "11.5px",
                                        "color": "#263c2f",
                                        "padding": "7px 9px",
                                        "border": "1px solid #e3eae1",
                                        "textAlign": "left",
                                        "minWidth": "86px",
                                        "width": "110px",
                                        "maxWidth": "210px",
                                        "overflow": "hidden",
                                        "textOverflow": "ellipsis",
                                    },
                                    style_cell_conditional=[
                                        {"if": {"column_id": "grower_name"}, "minWidth": "145px"},
                                        {"if": {"column_id": "field_id"}, "minWidth": "78px", "fontWeight": "700"},
                                        {"if": {"column_id": "latest_cdl_crop"}, "minWidth": "110px"},
                                        {"if": {"column_id": "soil_constraint"}, "minWidth": "150px"},
                                        {"if": {"column_id": "drainage_class"}, "minWidth": "150px"},
                                        {"if": {"column_id": "rotation_sequence"}, "minWidth": "145px"},
                                        {"if": {"column_id": "soil_health_score"}, "backgroundColor": "#f4f8f2"},
                                    ],
                                    style_data_conditional=[
                                        {
                                            "if": {"filter_query": "{soil_health_score} < 55", "column_id": "soil_health_score"},
                                            "backgroundColor": "#fbeee9",
                                            "color": "#8d3a27",
                                            "fontWeight": "700",
                                        },
                                        {
                                            "if": {"filter_query": "{soil_health_score} >= 70", "column_id": "soil_health_score"},
                                            "backgroundColor": "#e7f2e7",
                                            "color": "#245b3c",
                                            "fontWeight": "700",
                                        },
                                    ],
                                    style_filter={"backgroundColor": "#f4f8f3", "fontSize": "11px"},
                                    style_data={"whiteSpace": "normal", "height": "auto"},
                                ),
                                className="card flush",
                            ),
                        ],
                        id="explorer",
                        className="section",
                    ),
                    html.Section(
                        [
                            section_header(
                                "Methods, provenance & caveats",
                                "How this dashboard was built",
                                "The reusable skill reads the approved data-pipeline runtime, computes "
                                "analysis-ready tables and boundaries, records input hashes and parameters "
                                "in a provenance manifest, then serves this Dash app from those runtime "
                                "artifacts. Raw and generated data stay outside the repository.",
                            ),
                            html.Div(
                                [
                                    html.H3("Input layers in this build", className="card-heading"),
                                    html.P(
                                        f"Scope: {scope['label']} · {scope['field_count']} fields · "
                                        f"{scope['total_acres']:,.1f} acres. "
                                        f"Soil coverage {coverage['fields_with_soil']}/{scope['field_count']}, "
                                        f"weather coverage {coverage['fields_with_weather']}/{scope['field_count']}, "
                                        f"rotation coverage {coverage['fields_with_crop_rotation']}/{scope['field_count']}, "
                                        f"NDVI coverage {coverage['fields_with_ndvi']}/{scope['field_count']}.",
                                        className="card-kicker",
                                    ),
                                    html.Div(source_cards(manifest, scope["label"]), className="source-grid"),
                                ],
                                className="card",
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.H3("Caveats to carry into decisions", className="card-heading"),
                                            html.P(
                                                "Read these before treating any score or chart as a "
                                                "prescription.",
                                                className="card-kicker",
                                            ),
                                            html.Ul(caveat_items(manifest), className="caveat-list"),
                                        ],
                                        className="card",
                                    ),
                                    html.Div(
                                        [
                                            html.H3("Re-run or reuse this skill", className="card-heading"),
                                            html.P(
                                                "Run from the My Farm Advisor skills repo with the runtime "
                                                "Python environment; set DATA_PIPELINE_DATA_ROOT or pass "
                                                "--data-root. Use any grower slug (comma-separated or "
                                                "repeatable) to scope every field that grower manages.",
                                                className="card-kicker",
                                            ),
                                            code_block(
                                                [
                                                    "export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime",
                                                    "PYTHON=$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python",
                                                    "SKILL=my-farm-advisor/dashboard/row-crop-intelligence/src/row_crop_dashboard.py",
                                                    "",
                                                    "# validate runtime layers for all growers or one grower",
                                                    "$PYTHON $SKILL --grower all --check-inputs",
                                                    "$PYTHON $SKILL --grower ia-grower-01 --check-inputs",
                                                    "",
                                                    "# build runtime artifacts, then serve the Dash app",
                                                    "$PYTHON $SKILL --grower all --build",
                                                    "$PYTHON $SKILL --grower all --build --serve --port 8050",
                                                ]
                                            ),
                                            html.P(
                                                "Generated tables, boundaries and manifest live under "
                                                f"{data.artifact_dir}. The repository commits only source "
                                                "code, docs and validation checks—never runtime data.",
                                                className="muted-text",
                                            ),
                                        ],
                                        className="card",
                                    ),
                                ],
                                className="chart-grid two-col",
                            ),
                        ],
                        id="methods",
                        className="section",
                    ),
                ],
                className="container",
            ),
            html.Footer(
                [
                    html.Strong("Row Crop Intelligence Dashboard"),
                    f" · {manifest.get('skill', 'row-crop-intelligence')} v{manifest.get('version', '1.0.0')}"
                    f" · scope {scope['slug']} · built {generated}. ",
                    "Public data: USDA SSURGO & CDL, NASA POWER, Sentinel-2. "
                    "Screening and decision support only—verify with field sampling and local expertise.",
                ],
                className="footer",
            ),
        ]
    )


def create_app(artifact_dir: str | Path) -> Dash:
    data = DashboardData.load(artifact_dir)
    assets_dir = Path(__file__).resolve().parent / "assets"
    app = Dash(
        __name__,
        assets_folder=str(assets_dir),
        title="Row Crop Intelligence Dashboard",
        update_title=None,
        meta_tags=[
            {"name": "viewport", "content": "width=device-width, initial-scale=1"},
            {
                "name": "description",
                "content": "Grower-level row crop intelligence dashboard from cached public agricultural data.",
            },
        ],
    )
    app.layout = _layout(data)

    @app.callback(
        Output("kpi-grid", "children"),
        Output("scope-note", "children"),
        Output("findings-list", "children"),
        Output("actions-list", "children"),
        Output("soil-figure", "figure"),
        Output("soil-figure", "style"),
        Output("soil-scatter-figure", "figure"),
        Output("soil-detail", "children"),
        Output("crop-mix-figure", "figure"),
        Output("crop-mix-figure", "style"),
        Output("climate-trend-figure", "figure"),
        Output("climate-snapshot-figure", "figure"),
        Output("climate-stats", "children"),
        Output("climate-insight", "children"),
        Output("ndvi-figure", "figure"),
        Output("ndvi-figure", "style"),
        Output("ndvi-stats", "children"),
        Output("ndvi-insight", "children"),
        Output("field-table", "data"),
        Input("scope-grower", "value"),
        Input("scope-year", "value"),
    )
    def update_dashboard(grower_value: Any, year_value: Any) -> tuple[Any, ...]:
        fields_scope, year = filter_view(data, grower_value, year_value)
        cards, note = compute_kpis(data, fields_scope, year)
        findings = build_findings(data, fields_scope, year)
        actions = build_actions(data, fields_scope, year)
        climate = build_climate_insight(data, fields_scope, year)
        ndvi = build_ndvi_insight(data, fields_scope)

        lowest = fields_scope.loc[fields_scope["soil_health_score"].idxmin()]
        lowest_dict = {
            "field_id": str(lowest["field_id"]),
            "soil_health_score": float(lowest["soil_health_score"]),
            "county": str(lowest["county"]),
            "state": str(lowest["state"]),
            "area_acres": float(lowest["area_acres"]),
            "soil_constraint": str(lowest["soil_constraint"]),
            "drainage_class": str(lowest["drainage_class"]),
            "rotation_sequence": str(lowest["rotation_sequence"]),
            "soil_om_pct": float(lowest["soil_om_pct"]),
            "soil_ph": float(lowest["soil_ph"]),
            "soil_cec": float(lowest["soil_cec"]),
            "soil_awc_in": float(lowest["soil_awc_in"]),
            "dominant_soil": str(lowest["dominant_soil"]),
            "latest_cdl_crop": str(lowest["latest_cdl_crop"]),
        }
        soil_figure = build_soil_component_figure(data, fields_scope)
        crop_figure = build_crop_mix_figure(data, fields_scope)
        ndvi_figure = build_ndvi_figure(data, fields_scope)
        return (
            kpi_grid(cards),
            note,
            finding_list(findings),
            action_list(actions),
            soil_figure,
            _graph_style(soil_figure),
            build_soil_scatter_figure(data, fields_scope),
            soil_detail_card(lowest_dict, data.grower_display(str(lowest["grower"]))),
            crop_figure,
            _graph_style(crop_figure),
            build_climate_trend_figure(data, fields_scope, year),
            build_climate_snapshot_figure(data, fields_scope, year),
            mini_stat_grid(climate["stats"]),
            climate["text"],
            ndvi_figure,
            _graph_style(ndvi_figure),
            mini_stat_grid(ndvi["stats"]),
            ndvi["text"],
            build_table_records(fields_scope),
        )

    @app.callback(
        Output("map-figure", "figure"),
        Output("map-figure", "style"),
        Output("map-insight", "children"),
        Input("scope-grower", "value"),
        Input("scope-year", "value"),
        Input("map-metric", "value"),
    )
    def update_map(grower_value: Any, year_value: Any, metric: str) -> tuple[Any, Any, Any]:
        fields_scope, year = filter_view(data, grower_value, year_value)
        if metric not in MAP_METRICS:
            metric = "soil_health_score"
        map_figure = build_map_figure(data, fields_scope, metric)
        return (
            map_figure,
            _graph_style(map_figure),
            map_insight_children(data, fields_scope, metric),
        )

    return app
