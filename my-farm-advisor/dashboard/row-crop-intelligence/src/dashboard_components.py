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


def sampling_formula_card(manifest: dict[str, Any]) -> html.Div:
    params = manifest["parameters"].get("sampling", {})
    bands = params.get("soil_mix_bands", {})
    split = params.get("split_threshold", 60)
    thirty = params.get("three_zone_threshold", 80)
    crop_band = params.get("crop_health_mix_band", {"low": 0, "high": 0.18})
    return html.Div(
        [
            html.H3("How the mixed-field sampling score is built", className="card-heading"),
            html.P(
                "The sampling map is colored by the mixed-field score and the fixed absolute "
                "score split sets the design. Fields without real Sentinel-2 NDVI use the "
                "soil-only score and are tagged partial; no NDVI is invented.",
                className="card-kicker",
            ),
            html.Div(
                "mixed_field_score = 0.60 × soil_mix_score + 0.40 × crop_health_mix_score "
                "(where NDVI exists; otherwise soil_mix_score only, tagged partial).",
                className="formula",
            ),
            html.Div(
                "soil_mix_score = 0.60 × property_contrast + 0.40 × soil_type_diversity. "
                "property_contrast = mean of four 0–100 fixed-band spreads: OM "
                f"{bands.get('om_spread_pct_points', {}).get('low', 0):g}–"
                f"{bands.get('om_spread_pct_points', {}).get('high', 4):g} pp · AWC "
                f"{bands.get('awc_spread_in_per_in', {}).get('low', 0):g}–"
                f"{bands.get('awc_spread_in_per_in', {}).get('high', 0.06):g} in/in · clay "
                f"{bands.get('clay_spread_pct_points', {}).get('low', 0):g}–"
                f"{bands.get('clay_spread_pct_points', {}).get('high', 20):g} pp · drainage "
                f"{bands.get('drainage_spread_classes', {}).get('low', 0):g}–"
                f"{bands.get('drainage_spread_classes', {}).get('high', 2.5):g} classes.",
                className="formula",
            ),
            html.Div(
                "component weight = equal-area SSURGO map-unit share (EPSG:5070) × "
                "normalized comppct_r; OM/clay from shallowest horizon, AWC "
                "thickness-weighted across horizons, drainage class from component; "
                "spreads are weighted p90 − p10. soil_type_diversity = linear 1–10 "
                "inverse Simpson effective map units (1 / Σp²) mapped to 0–100. "
                f"crop_health_mix_score = linear {crop_band.get('low', 0):g}–"
                f"{crop_band.get('high', 0.18):g} NDVI units of median per-scene "
                "within-field p90 − p10 across all real scenes/seasons.",
                className="formula",
            ),
            html.Div(
                [
                    html.Span(f"Fixed split: score ≥{split:g} → zone sampling (2–3 zones)", className="tag"),
                    html.Span(f"score ≥{thirty:g} → 3 zones; {split:g}–79 → 2 zones", className="tag"),
                    html.Span(f"score <{split:g} → one simple composite sample", className="tag"),
                    html.Span("Design is separate from sampling urgency / priority", className="tag"),
                ],
                className="tag-row",
            ),
            html.P(
                "Bands are fixed agronomic screening bands, never per-grower quantiles. "
                "Sampling priority (High/Medium/Routine) comes from check-in soil flags; "
                "the design threshold alone does not set urgency.",
                className="muted-text",
            ),
        ],
        className="card",
    )


def sampling_insight_card() -> html.Div:
    return html.Div(
        [
            html.P("Sampling plan", className="eyebrow", style={"color": "#5c7966"}),
            html.H3("Zone vs. simple composite recommendation", className="card-heading"),
            html.Div(id="sampling-stats", className="mini-grid"),
            html.P(id="sampling-insight", className="insight-text"),
            html.P(
                "Missing NDVI is shown as unavailable, never as healthy or low. Partial "
                "scores combine soil property contrast and soil-type diversity only; they "
                "are not comparable to full scores without noting the coverage gap.",
                className="muted-text",
            ),
        ],
        className="card",
    )


def spray_methods_card(manifest: dict[str, Any]) -> html.Div:
    params = manifest["parameters"].get("spray_days", {})
    thresholds = params.get("thresholds", {})
    return html.Div(
        [
            html.P("Spray-window screen", className="eyebrow", style={"color": "#5c7966"}),
            html.H3("Weather-suitable spray days", className="card-heading"),
            html.Div(id="spray-stats", className="mini-grid"),
            html.P(id="spray-insight", className="insight-text"),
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
                        (
                            "Fixed day thresholds",
                            f"Wind WS10M ≤ {thresholds.get('wind_ms_max', 4.5)} m/s, "
                            f"precipitation ≤ {thresholds.get('precip_mm_max', 0.2)} mm, "
                            f"mean temp {thresholds.get('temp_c_min', 5):g}–"
                            f"{thresholds.get('temp_c_max', 30):g}°C, "
                            f"RH ≤ {thresholds.get('rh_pct_max', 90):g}%.",
                        ),
                        (
                            "Farm-day aggregation",
                            "Daily weather variables are averaged across each farm's fields "
                            "first, then thresholds are applied to that farm-day. Counts are "
                            "reported by farm, year and Apr–Oct month with suitable share.",
                        ),
                        (
                            "Stressed-field comparison",
                            "The lower panel stacks watchlist flags (low crop health, poor "
                            "drainage, low organic matter, low Soil Health Score) per grower. "
                            "Weather is gridded at field centroids, so this comparison is "
                            "farm-level screening, not causal.",
                        ),
                    ]
                ],
                className="definition-grid",
            ),
        ],
        className="card",
    )


def checkin_pages(
    payloads: list[dict[str, Any]],
    manifest: dict[str, Any],
    artifact_dir: Any = None,
) -> list[Any]:
    sampling = manifest.get("parameters", {}).get("sampling", {})
    spray_params = manifest.get("parameters", {}).get("spray_days", {})
    thresholds = manifest.get("parameters", {}).get("checkin", {})
    spray_thr = spray_params.get("thresholds", {})
    threshold = sampling.get("split_threshold", 60)
    partial_label = sampling.get(
        "partial_ndvi_label", "Partial — soil only; NDVI unavailable."
    )
    zone_label = sampling.get("zone_label", "Zone sampling (2–3 zones)")
    simple_label = sampling.get("simple_label", "Simple composite sample")
    pages: list[Any] = []
    for payload in payloads:
        spray = payload.get("spray", {})
        season_days = spray.get("season_days")
        cards = [
            ("Fields", str(payload["field_count"])),
            ("Acres", f"{payload['acres']:,.1f}"),
            ("Watchlist", f"{payload['watch_count']} of {payload['field_count']}"),
            ("Zone sampling", f"{payload['zone_count']} of {payload['field_count']}"),
            (
                "Good spray days",
                f"{season_days:.1f}" if season_days is not None else "—",
            ),
        ]
        flag_counts = [
            html.Span(
                [
                    f"{item['label']} ",
                    html.B(f"{item['count']}"),
                ],
                className=f"flag-chip flag-{item['key']}",
            )
            for item in payload.get("flag_counts", [])
        ]
        rows: list[Any] = []
        for field in payload.get("watch_fields", []):
            chips = [
                html.Span(
                    [
                        html.Strong(flag["label"]),
                        html.Small(flag["evidence"]),
                    ],
                    className=f"flag-chip flag-{flag['key']}",
                )
                for flag in field.get("flags", [])
            ]
            design_class = "plan-zone" if field["sampling_design_code"] == "zone" else "plan-simple"
            score_text = (
                f"Mixed score {field['mixed_field_score']:.1f}"
                if field.get("mixed_field_score") is not None
                else "Mixed score —"
            )
            rows.append(
                html.Tr(
                    [
                        html.Td(
                            [
                                html.Strong(field["field_id"]),
                                html.Small(
                                    f"{field['county']} · "
                                    f"{float(field['acres']):,.0f} ac"
                                    if field.get("acres") is not None
                                    else f"{field['county']}"
                                ),
                            ],
                            className="checkin-field-cell",
                        ),
                        html.Td(chips, className="checkin-flags-cell"),
                        html.Td(
                            [
                                html.Span(field["sampling_design"], className=f"plan {design_class}"),
                                html.Div(partial_label, className="partial")
                                if field.get("partial")
                                else None,
                                html.Small(
                                    f"{score_text} · {field['sampling_priority']} sampling priority"
                                ),
                            ],
                            className="checkin-plan-cell",
                        ),
                        html.Td(field["next_check"], className="checkin-next-cell"),
                    ]
                )
            )
        if rows:
            table = html.Table(
                [
                    html.Thead(
                        html.Tr(
                            [
                                html.Th("Field"),
                                html.Th("Watch flags and evidence"),
                                html.Th("Sampling plan"),
                                html.Th("Next check"),
                            ]
                        )
                    ),
                    html.Tbody(rows),
                ],
                className="watch-table",
            )
        else:
            table = html.P("No fields carry a watch flag in this grower scope.", className="none")
        spray_line = (
            f"{spray.get('season_label', '')}: {season_days:.1f} weather-suitable spray days "
            "in the Apr–Oct season"
            if season_days is not None
            else spray.get("season_label", "No spray-day data")
        )
        if spray.get("best_month"):
            spray_line += (
                f"; best month {spray['best_month']} ({spray['best_month_days']:.1f} days/month)"
            )
        spray_line += "."
        clear_text = (
            f"No watch flags: {', '.join(payload.get('clear_fields', []))}."
            if payload.get("clear_fields")
            else ""
        )
        printable = None
        if artifact_dir is not None:
            printable = html.Div(
                [
                    html.Span("Standalone printable HTML: ", className="muted-text"),
                    html.Code(f"{artifact_dir}/checkins/{payload['grower']}_checkin.html"),
                    html.A(
                        "Open printable one-page check-in",
                        href=f"/printable-checkin/{payload['grower']}",
                        target="_blank",
                        className="checkin-print-link",
                    ),
                ],
                className="checkin-print-row",
            )
        pages.append(
            html.Article(
                [
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.P(
                                        "My Farm Advisor · Grower check-in",
                                        className="eyebrow",
                                        style={"color": "#5c7966"},
                                    ),
                                    html.H2(payload["grower_name"]),
                                    html.P(
                                        f"{payload['state']} · {payload['field_count']} fields · "
                                        f"{payload['acres']:,.1f} acres · "
                                        f"{payload.get('spray', {}).get('season_label', '')}",
                                        className="card-kicker",
                                    ),
                                ]
                            ),
                            html.Div(
                                [
                                    html.Span("Generated ", className="muted-text"),
                                    html.Strong(payload["built_at"]),
                                    html.Br(),
                                    html.Span("One page per grower · printable", className="muted-text"),
                                ],
                                className="checkin-meta",
                            ),
                        ],
                        className="checkin-top",
                    ),
                    html.Div(mini_stat_grid(cards), className="checkin-stats"),
                    html.Div(
                        [
                            html.Span(
                                f"Sampling rule: score ≥{threshold:g} → {zone_label}; below → {simple_label}."
                            ),
                            html.Span(
                                f"NDVI coverage: {payload['ndvi_covered']} of "
                                f"{payload['field_count']} fields; {payload['partial_count']} "
                                f"field(s) scored soil-only and marked “{partial_label}”."
                            ),
                        ],
                        className="checkin-coverage",
                    ),
                    html.Div(
                        [
                            html.Div(
                                [
                                    html.H3("Watchlist flags", className="card-heading"),
                                    html.Div(flag_counts, className="tag-row"),
                                ],
                                className="checkin-panel",
                            ),
                            html.Div(
                                [
                                    html.H3("Spray window context", className="card-heading"),
                                    html.P(
                                        f"{spray_line} Weather is gridded at field centroids and "
                                        "these generic thresholds are a screening aid, not a "
                                        "product label or field-trafficability test.",
                                        className="card-kicker",
                                    ),
                                ],
                                className="checkin-panel",
                            ),
                        ],
                        className="checkin-panels",
                    ),
                    table,
                    html.P(clear_text, className="muted-text") if clear_text else None,
                    printable,
                    html.P(
                        "Screening and decision support only. Check-in flags: low crop health = "
                        f"covered five-year mean peak NDVI < {float(thresholds.get('low_crop_health_peak_ndvi_lt', 0.65)):.2f} "
                        "(missing NDVI is unavailable, not low or healthy); low organic matter = "
                        f"field-average OM < {float(thresholds.get('low_organic_matter_pct', 3.0)):.1f}%; "
                        "poor drainage = poorly or very poorly drained; low soil "
                        f"score = Soil Health Score < {float(thresholds.get('low_soil_health_score_lt', 55.0)):.0f}. "
                        f"Spray-day thresholds: wind ≤ {spray_thr.get('wind_ms_max', 4.5)} m/s, "
                        f"precipitation ≤ {spray_thr.get('precip_mm_max', 0.2)} mm, mean temperature "
                        f"{spray_thr.get('temp_c_min', 5):g}–{spray_thr.get('temp_c_max', 30):g}°C, "
                        f"RH ≤ {spray_thr.get('rh_pct_max', 90):g}%. Verify with field scouting, "
                        "current soil tests and local expertise.",
                        className="checkin-foot",
                    ),
                ],
                className="checkin-page",
            )
        )
    return pages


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
    "checkin_pages",
    "climate_insight_card",
    "climate_methods",
    "code_block",
    "finding_list",
    "kpi_grid",
    "mini_stat_grid",
    "ndvi_insight_card",
    "sampling_formula_card",
    "sampling_insight_card",
    "section_header",
    "soil_detail_card",
    "soil_explainer_card",
    "soil_formula_card",
    "source_cards",
    "spray_methods_card",
    "tag_row",
    "weight_rows",
]
