"""Reusable Dash layout pieces for the Row Crop Intelligence dashboard."""

from __future__ import annotations

from typing import Any, Iterable

from dash import dcc, html

SOIL_WEIGHT_LABELS = [
    ("om", "Organic matter", "#264f38"),
    ("ph", "pH", "#5f8f67"),
    ("cec", "CEC", "#2c6e8f"),
    ("awc", "Available water", "#80abc3"),
    ("drainage", "Drainage", "#c58b2b"),
]


def section_header(
    kicker: str,
    title: str,
    description: str,
    control: Any | None = None,
) -> html.Div:
    children: list[Any] = [
        html.Div(
            [
                html.P(kicker, className="eyebrow", style={"color": "#5c7966"}),
                html.H2(title),
                html.P(description),
            ],
            className="section-head-copy",
        )
    ]
    if control is not None:
        children.append(html.Div(control, className="section-control"))
    return html.Div(children, className="section-head")


def kpi_grid(cards: Iterable[dict[str, str]]) -> list[html.Div]:
    return [
        html.Div(
            [
                html.Div(card["label"], className="kpi-label"),
                html.Div(card["value"], className="kpi-value"),
                html.Div(card["sub"], className="kpi-sub"),
            ],
            className="kpi-card",
            style={"--accent": card.get("accent", "#27523b")},
        )
        for card in cards
    ]


def finding_list(items: Iterable[tuple[str, str]]) -> list[html.Li]:
    return [
        html.Li(
            [
                html.Span(f"{index:02d}", className="insight-num"),
                html.Div([html.Strong(f"{tag}. "), text]),
            ]
        )
        for index, (tag, text) in enumerate(items, start=1)
    ]


def action_list(items: Iterable[tuple[str, str]]) -> list[html.Li]:
    return [
        html.Li(
            [
                html.Span(f"{index:02d}", className="insight-num"),
                html.Div([html.Strong(f"{title}. "), text]),
            ]
        )
        for index, (title, text) in enumerate(items, start=1)
    ]


def mini_stat_grid(stats: Iterable[tuple[str, str]]) -> list[html.Div]:
    return [
        html.Div(
            [html.Span(label), html.Strong(value)],
            className="mini-stat",
        )
        for label, value in stats
    ]


def weight_rows(weights: dict[str, float]) -> list[html.Div]:
    rows: list[html.Div] = []
    for key, label, color in SOIL_WEIGHT_LABELS:
        weight = float(weights.get(key, 0.0))
        rows.append(
            html.Div(
                [
                    html.Span(label),
                    html.Div(
                        html.Div(
                            className="weight-fill",
                            style={"width": f"{weight * 100:.0f}%", "background": color},
                        ),
                        className="weight-track",
                    ),
                    html.Span(f"{weight:.0%}", className="weight-value"),
                ],
                className="weight-row",
            )
        )
    return rows


def tag_row(tags: Iterable[str]) -> html.Div:
    return html.Div(
        [html.Span(str(tag), className="tag") for tag in tags],
        className="tag-row",
    )


def soil_formula_card(manifest: dict[str, Any]) -> html.Div:
    params = manifest["parameters"]
    weights = params["soil_weights"]
    drainage = params["drainage_scores"]
    drainage_text = ", ".join(
        f"{label} {int(score)}" for label, score in drainage.items()
    )
    return html.Div(
        [
            html.H3("How the Soil Health Score is built", className="card-heading"),
            html.P(
                "A transparent 0–100 screening index combines five SSURGO properties "
                "with fixed agronomic bands. Because the bands are fixed, adding a field "
                "does not change an existing field's score.",
                className="card-kicker",
            ),
            html.Div(weight_rows(weights), className="weight-rows"),
            html.Div(
                "Organic matter: linear 1–8%  ·  pH: 100 inside 6.0–7.0, linear to 0 at "
                "4.5/8.5  ·  CEC: linear 5–35  ·  AWC: linear 1.5–10 in  ·  "
                f"Drainage: {drainage_text}",
                className="formula",
            ),
            html.P(
                "Scores are screening indicators from survey data, not lab fertility "
                "results, yield predictions, or a substitute for field sampling.",
                className="muted-text",
            ),
        ],
        className="card",
    )


def soil_detail_card(field_row: dict[str, Any], grower_name: str) -> list[Any]:
    return [
        html.P("Lowest-scoring field in the current view", className="eyebrow", style={"color": "#5c7966"}),
        html.H3(
            f"{field_row['field_id']} — {field_row['soil_health_score']:.1f}/100",
            className="card-heading",
            style={"fontSize": "20px", "marginBottom": "2px"},
        ),
        html.P(
            f"{grower_name} · {field_row['county']} County, {field_row['state']} · "
            f"{field_row['area_acres']:,.0f} acres",
            className="card-kicker",
        ),
        tag_row(
            [
                f"Primary constraint: {field_row['soil_constraint']}",
                f"{field_row['drainage_class']}",
                f"Rotation {field_row['rotation_sequence']}",
            ]
        ),
        html.Div(
            mini_stat_grid(
                [
                    ("Organic matter", f"{field_row['soil_om_pct']:.1f}%"),
                    ("pH", f"{field_row['soil_ph']:.2f}"),
                    ("CEC", f"{field_row['soil_cec']:.1f} meq/100g"),
                    ("AWC", f"{field_row['soil_awc_in']:.1f} in"),
                    ("Dominant soil", str(field_row["dominant_soil"])[:28]),
                    ("2023 CDL crop", str(field_row["latest_cdl_crop"])),
                ]
            ),
            style={"marginTop": "12px"},
        ),
        html.P(
            f"Component record: OM {field_row['soil_om_pct']:.1f}%, pH "
            f"{field_row['soil_ph']:.2f}, CEC {field_row['soil_cec']:.1f}, AWC "
            f"{field_row['soil_awc_in']:.1f} in. Verify the limiting property with a "
            "current soil test before changing lime, nutrient or organic-matter plans.",
            className="muted-text",
        ),
    ]


def soil_explainer_card() -> html.Div:
    return html.Div(
        [
            html.H3("Reading the soil charts", className="card-heading"),
            html.P(
                "The stacked bar shows how much each weighted component contributes to a "
                "field's total score; the right-hand scatter compares the two properties "
                "with the largest weights, organic matter and CEC. Bubble size is available "
                "water capacity and color identifies the grower.",
                className="card-kicker",
            ),
            html.P(
                "A low score is a prompt to investigate the named constraint, not an "
                "automatic prescription. Survey-derived properties can lag management, and "
                "within-field variability is not represented by a single summary value.",
                className="insight-line",
            ),
        ],
        className="card",
    )


def climate_insight_card() -> html.Div:
    return html.Div(
        [
            html.Div(
                [
                    html.P("Seasonal climate signal", className="eyebrow", style={"color": "#5c7966"}),
                    html.H3("What the weather layers say", className="card-heading"),
                ]
            ),
            html.Div(id="climate-stats", className="mini-grid"),
            html.P(id="climate-insight", className="insight-text"),
            html.P(
                "NASA POWER is gridded weather at field centroids; fields on the same farm "
                "share nearly identical values. Use the year selector to compare a single "
                "growing season with the multi-year average, and treat climate as context "
                "for risk—not as a yield forecast.",
                className="muted-text",
            ),
        ],
        className="card",
    )


def ndvi_insight_card() -> html.Div:
    return html.Div(
        [
            html.P("Sentinel-2 crop health", className="eyebrow", style={"color": "#5c7966"}),
            html.H3("Partial coverage, shown honestly", className="card-heading"),
            html.Div(id="ndvi-stats", className="mini-grid"),
            html.P(id="ndvi-insight", className="insight-text"),
            html.P(
                "Peak NDVI is the highest Apr 1–Oct 31 scene mean for each field-year after "
                "clipping the vegetation raster to the field boundary. Uncovered fields are "
                "left blank rather than filled with synthetic values.",
                className="muted-text",
            ),
        ],
        className="card",
    )


def climate_methods() -> html.Div:
    return html.Div(
        [
            html.P("Season window", className="eyebrow", style={"color": "#5c7966"}),
            html.H3("Weather definitions", className="card-heading"),
            html.Div(
                [
                    html.Div(
                        [
                            html.Strong(label),
                            html.P(text),
                        ],
                        className="definition-card",
                    )
                    for label, text in [
                        ("Growing season", "April 1 – October 31 for every available weather year."),
                        ("Growing degree days", "Daily mean capped at 30°C and floored at 10°C, minus 10°C base; summed over the season."),
                        ("Heat-stress days", "Days with daily maximum temperature at or above 35°C."),
                        ("Moisture metrics", "Season precipitation total, wet days at or above 1 mm, and longest run of days below 1 mm."),
                    ]
                ],
                className="definition-grid",
            ),
        ],
        className="card",
    )


def source_cards(manifest: dict[str, Any], scope_label: str) -> list[html.Div]:
    scope = manifest["scope"]
    years = manifest["years"]
    counts = manifest["coverage"]
    weather_years = years["weather"]
    cdl_years = years["cdl"]
    ndvi_years = years.get("ndvi", [])
    return [
        html.Div(
            [
                html.H4("Field boundaries"),
                html.P(
                    f"USDA Crop Sequence Boundaries / field GeoJSON in WGS84 (EPSG:4326) for "
                    f"{scope['field_count']} fields across {scope['grower_count']} grower(s)."
                ),
            ],
            className="source-card",
        ),
        html.Div(
            [
                html.H4("Soil — SSURGO"),
                html.P(
                    "Field-area-weighted SSURGO components: organic matter, pH, CEC, "
                    "available water capacity, clay/sand, dominant soil, drainage class and "
                    "erosion risk. Refreshed for all fields in this runtime."
                ),
            ],
            className="source-card",
        ),
        html.Div(
            [
                html.H4("Weather — NASA POWER"),
                html.P(
                    f"Daily meteorology summarized over growing seasons "
                    f"{min(weather_years)}–{max(weather_years)} for "
                    f"{counts['fields_with_weather']} fields."
                ),
            ],
            className="source-card",
        ),
        html.Div(
            [
                html.H4("Crops — USDA CDL"),
                html.P(
                    f"Annual crop-class fractions and rotation history "
                    f"{min(cdl_years)}–{max(cdl_years)} for "
                    f"{counts['fields_with_crop_rotation']} fields; rotation diversity is a "
                    "sustainability indicator."
                ),
            ],
            className="source-card",
        ),
        html.Div(
            [
                html.H4("Vegetation — Sentinel-2 NDVI"),
                html.P(
                    f"Clipped scene means from Sentinel-2 vegetation rasters for "
                    f"{counts['fields_with_ndvi']} of {scope['field_count']} fields"
                    + (
                        f" ({min(ndvi_years)}–{max(ndvi_years)})."
                        if ndvi_years
                        else " (no coverage in this scope)."
                    )
                ),
            ],
            className="source-card",
        ),
    ]


def caveat_items(manifest: dict[str, Any]) -> list[html.Li]:
    items = list(manifest.get("caveats", []))
    if not items:
        items = [
            "Soil Health Score is a screening index, not a lab test or yield prediction.",
            "Sentinel-2 NDVI is shown only for fields with real scene coverage.",
        ]
    return [html.Li(item) for item in items]


def code_block(lines: Iterable[str]) -> html.Pre:
    return html.Pre("\n".join(lines), className="code-block")


def stat_placeholder() -> html.Div:
    return html.Div([html.Span("Loading"), html.Strong("—")], className="mini-stat")


__all__ = [
    "action_list",
    "caveat_items",
    "climate_insight_card",
    "climate_methods",
    "code_block",
    "finding_list",
    "kpi_grid",
    "mini_stat_grid",
    "ndvi_insight_card",
    "section_header",
    "soil_detail_card",
    "soil_explainer_card",
    "soil_formula_card",
    "source_cards",
    "tag_row",
    "weight_rows",
]
