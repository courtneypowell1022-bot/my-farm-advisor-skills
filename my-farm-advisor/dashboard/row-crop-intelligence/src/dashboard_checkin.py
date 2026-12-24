"""Grower check-in payloads and printable HTML report renderer.

This module is deliberately independent of Dash so the data builder can write
standalone one-page HTML check-ins while the app reuses the same payload logic
for its in-app Grower check-in section.
"""

from __future__ import annotations

import html
import math
from typing import Any

import pandas as pd

MONTH_NAMES = {
    1: "January",
    2: "February",
    3: "March",
    4: "April",
    5: "May",
    6: "June",
    7: "July",
    8: "August",
    9: "September",
    10: "October",
    11: "November",
    12: "December",
}

FLAG_DEFS = [
    ("flag_low_crop_health", "Low crop health"),
    ("flag_poor_drainage", "Poor drainage"),
    ("flag_low_organic_matter", "Low organic matter"),
    ("flag_low_soil_health", "Low Soil Health Score"),
]


def _get(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    if hasattr(row, key):
        return getattr(row, key)
    try:
        return row[key]
    except Exception:
        return default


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


def _num(value: Any, digits: int = 1) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if not math.isfinite(number):
        return "—"
    return f"{number:,.{digits}f}"


def field_flag_details(row: Any, manifest: dict[str, Any]) -> list[dict[str, str]]:
    """Return human-readable check-in flags and evidence for one field row."""
    params = manifest.get("parameters", {}).get("checkin", {})
    details: list[dict[str, str]] = []
    if _is_true(_get(row, "flag_low_crop_health", False)):
        threshold = float(params.get("low_crop_health_peak_ndvi_lt", 0.65))
        ndvi = _get(row, "ndvi_peak_mean")
        details.append(
            {
                "key": "low_crop_health",
                "label": "Low crop health",
                "evidence": f"Peak NDVI {_num(ndvi, 2)} < {threshold:.2f}",
            }
        )
    if _is_true(_get(row, "flag_poor_drainage", False)):
        details.append(
            {
                "key": "poor_drainage",
                "label": "Poor drainage",
                "evidence": str(_get(row, "drainage_class", "Drainage concern") or "Drainage concern"),
            }
        )
    if _is_true(_get(row, "flag_low_organic_matter", False)):
        threshold = float(params.get("low_organic_matter_pct", params.get("low_organic_matter_pct_lt", 3.0)))
        details.append(
            {
                "key": "low_organic_matter",
                "label": "Low organic matter",
                "evidence": f"OM {_num(_get(row, 'soil_om_pct'), 1)}% < {threshold:.1f}%",
            }
        )
    if _is_true(_get(row, "flag_low_soil_health", False)):
        threshold = float(params.get("low_soil_health_score_lt", 55.0))
        details.append(
            {
                "key": "low_soil_health",
                "label": "Low Soil Health Score",
                "evidence": f"Score {_num(_get(row, 'soil_health_score'), 1)} < {threshold:.0f}",
            }
        )
    return details


def next_check_text(flags: list[dict[str, str]], sampling_design_code: str) -> str:
    keys = {item["key"] for item in flags}
    if "low_crop_health" in keys:
        base = "Scout canopy and verify the NDVI pattern"
    elif "poor_drainage" in keys:
        base = "Review drainage and field-access timing"
    elif "low_organic_matter" in keys:
        base = "Soil-test organic matter and fertility"
    elif "low_soil_health" in keys:
        base = "Soil-test the limiting constraint"
    else:
        base = "Routine check"
    if str(sampling_design_code) == "zone":
        return f"{base}; collect 2–3 zone samples"
    return f"{base}; one composite sample is enough"


def _grower_spray_summary(
    spray: pd.DataFrame, grower: str, year: Any
) -> dict[str, Any]:
    if spray is None or spray.empty:
        return {
            "season_days": None,
            "season_label": "No spray-day data",
            "best_month": None,
            "best_month_days": None,
            "monthly": [],
        }
    sub = spray[spray["grower"].astype(str) == str(grower)].copy()
    if year not in (None, "", "all"):
        try:
            sub = sub[sub["year"].astype(int) == int(year)].copy()
            season_label = f"{int(year)} growing season · Apr–Oct"
        except (TypeError, ValueError):
            season_label = "5-year average · Apr–Oct"
    else:
        season_label = "5-year average · Apr–Oct"
    if sub.empty:
        return {
            "season_days": None,
            "season_label": season_label,
            "best_month": None,
            "best_month_days": None,
            "monthly": [],
        }
    season_by_farm_year = sub.groupby(["farm", "year"], as_index=False)["spray_days"].sum()
    season_days = float(season_by_farm_year["spray_days"].mean())
    by_month = (
        sub.groupby("month", as_index=False)["spray_days"]
        .mean()
        .sort_values("month")
    )
    monthly = [
        {
            "month": int(row.month),
            "label": MONTH_NAMES.get(int(row.month), str(int(row.month))).upper()[:3],
            "days": round(float(row.spray_days), 1),
        }
        for row in by_month.itertuples()
    ]
    best = by_month.loc[by_month["spray_days"].idxmax()] if not by_month.empty else None
    return {
        "season_days": round(season_days, 1),
        "season_label": season_label,
        "best_month": MONTH_NAMES.get(int(best.month), "") if best is not None else None,
        "best_month_days": round(float(best.spray_days), 1) if best is not None else None,
        "monthly": monthly,
    }


def build_checkin_payloads(
    fields: pd.DataFrame,
    spray: pd.DataFrame,
    manifest: dict[str, Any],
    year: Any = "all",
) -> list[dict[str, Any]]:
    """Build one grower check-in payload per grower in the manifest scope."""
    payloads: list[dict[str, Any]] = []
    built_at = str(manifest.get("generated_at", ""))[:10] or "runtime build"
    checkin_params = manifest.get("parameters", {}).get("checkin", {})
    for grower in manifest.get("scope", {}).get("growers", []):
        slug = str(grower["slug"])
        sub = fields[fields["grower"].astype(str) == slug].copy()
        if sub.empty:
            continue
        if "watch_flag_count" in sub.columns:
            sub["watch_flag_count"] = pd.to_numeric(sub["watch_flag_count"], errors="coerce").fillna(0)
        else:
            sub["watch_flag_count"] = 0

        watch_df = sub[sub["watch_flag_count"] > 0].sort_values(
            ["watch_flag_count", "soil_health_score", "field_id"],
            ascending=[False, True, True],
        )
        clear_df = sub[sub["watch_flag_count"] <= 0].sort_values("field_id")

        watch_fields: list[dict[str, Any]] = []
        for row in watch_df.itertuples():
            details = field_flag_details(row, manifest)
            design_code = str(_get(row, "sampling_design_code", "simple") or "simple")
            watch_fields.append(
                {
                    "field_id": str(_get(row, "field_id", "")),
                    "county": str(_get(row, "county", "") or ""),
                    "acres": _get(row, "area_acres"),
                    "flags": details,
                    "flag_count": int(_get(row, "watch_flag_count", 0) or 0),
                    "sampling_design": str(_get(row, "sampling_design", "") or ""),
                    "sampling_design_code": design_code,
                    "sampling_priority": str(_get(row, "sampling_priority", "Routine") or "Routine"),
                    "mixed_field_score": _get(row, "mixed_field_score"),
                    "partial": _is_true(_get(row, "sampling_partial", False)),
                    "soil_health_score": _get(row, "soil_health_score"),
                    "drainage_class": str(_get(row, "drainage_class", "") or ""),
                    "soil_om_pct": _get(row, "soil_om_pct"),
                    "ndvi_peak_mean": _get(row, "ndvi_peak_mean"),
                    "soil_constraint": str(_get(row, "soil_constraint", "") or ""),
                    "next_check": next_check_text(details, design_code),
                }
            )

        flag_counts = []
        for key, label in FLAG_DEFS:
            count = int(sub[key].fillna(False).astype(bool).sum()) if key in sub.columns else 0
            flag_counts.append({"key": key.replace("flag_", ""), "label": label, "count": count})

        ndvi_covered = int(
            (
                sub["has_ndvi"].fillna(False).astype(bool)
                if "has_ndvi" in sub.columns
                else pd.Series(False, index=sub.index)
            ).sum()
        )
        partial_count = (
            int(sub["sampling_partial"].fillna(False).astype(bool).sum())
            if "sampling_partial" in sub.columns
            else 0
        )
        zone_count = (
            int((sub["sampling_design_code"].astype(str) == "zone").sum())
            if "sampling_design_code" in sub.columns
            else 0
        )
        simple_count = int(len(sub) - zone_count)
        states = [s for s in sub.get("state", pd.Series(dtype=str)).dropna().astype(str).unique() if s]
        state_text = ", ".join(states[:3]) if states else ""
        spray_summary = _grower_spray_summary(spray, slug, year)

        payloads.append(
            {
                "grower": slug,
                "grower_name": str(grower.get("display_name") or slug),
                "state": state_text,
                "built_at": built_at,
                "field_count": int(len(sub)),
                "acres": float(pd.to_numeric(sub["area_acres"], errors="coerce").sum()),
                "watch_fields": watch_fields,
                "watch_count": int(len(watch_fields)),
                "clear_fields": [str(v) for v in clear_df["field_id"].tolist()],
                "flag_counts": flag_counts,
                "zone_count": zone_count,
                "simple_count": simple_count,
                "partial_count": partial_count,
                "ndvi_covered": ndvi_covered,
                "spray": spray_summary,
                "thresholds": checkin_params,
            }
        )
    return payloads


# ---------------------------------------------------------------------------
# standalone printable HTML
# ---------------------------------------------------------------------------
def render_checkin_html(payload: dict[str, Any], manifest: dict[str, Any]) -> str:
    """Render a self-contained one-page HTML check-in for printing or saving."""
    e = html.escape
    sampling = manifest.get("parameters", {}).get("sampling", {})
    spray_params = manifest.get("parameters", {}).get("spray_days", {})
    thresholds = payload.get("thresholds", {})
    threshold = sampling.get("split_threshold", 60)
    low_ndvi = thresholds.get("low_crop_health_peak_ndvi_lt", 0.65)
    low_om = thresholds.get("low_organic_matter_pct", thresholds.get("low_organic_matter_pct_lt", 3.0))
    low_sh = thresholds.get("low_soil_health_score_lt", 55.0)
    spray_thr = spray_params.get("thresholds", {})
    zone_label = sampling.get("zone_label", "Zone sampling (2–3 zones)")
    simple_label = sampling.get("simple_label", "Simple composite sample")
    partial_label = sampling.get(
        "partial_ndvi_label", "Partial — soil only; NDVI unavailable."
    )

    summary_cards = [
        ("Fields", f"{payload['field_count']}"),
        ("Acres", f"{payload['acres']:,.1f}"),
        ("Watchlist", f"{payload['watch_count']} of {payload['field_count']}"),
        ("Zone sampling", f"{payload['zone_count']} of {payload['field_count']}"),
        (
            "Good spray days",
            (
                f"{payload['spray']['season_days']:.1f}"
                if payload["spray"].get("season_days") is not None
                else "—"
            ),
        ),
    ]
    cards_html = "".join(
        f'<div class="stat"><span>{e(label)}</span><strong>{e(value)}</strong></div>'
        for label, value in summary_cards
    )
    flag_legend = "".join(
        f'<span class="flag-chip flag-{e(item["key"])}">{e(item["label"])} '
        f'<b>{item["count"]}</b></span>'
        for item in payload.get("flag_counts", [])
    )

    rows_html: list[str] = []
    for field in payload.get("watch_fields", []):
        chips = "".join(
            f'<span class="flag-chip flag-{e(flag["key"])}">{e(flag["label"])}'
            f'<small>{e(flag["evidence"])}</small></span>'
            for flag in field["flags"]
        )
        design_tag = (
            f'<span class="plan plan-zone">{e(field["sampling_design"])}</span>'
            if field["sampling_design_code"] == "zone"
            else f'<span class="plan plan-simple">{e(field["sampling_design"])}</span>'
        )
        partial_tag = (
            f'<div class="partial">{e(partial_label)}</div>' if field["partial"] else ""
        )
        score_text = (
            f"Mixed score {field['mixed_field_score']:.1f}"
            if field.get("mixed_field_score") is not None
            and not pd.isna(field.get("mixed_field_score"))
            else "Mixed score —"
        )
        rows_html.append(
            "<tr>"
            f'<td class="field-cell"><strong>{e(field["field_id"])}</strong>'
            f'<small>{e(field["county"])} · {_num(field.get("acres"), 0)} ac</small></td>'
            f'<td class="flags-cell">{chips}</td>'
            f'<td class="plan-cell">{design_tag}{partial_tag}'
            f'<small>{e(score_text)} · {e(field["sampling_priority"])} sampling priority</small></td>'
            f'<td class="next-cell">{e(field["next_check"])}</td>'
            "</tr>"
        )
    if rows_html:
        table_html = (
            '<table class="watch-table"><thead><tr>'
            "<th>Field</th><th>Watch flags and evidence</th>"
            "<th>Sampling plan</th><th>Next check</th>"
            "</tr></thead><tbody>"
            + "".join(rows_html)
            + "</tbody></table>"
        )
    else:
        table_html = '<p class="none">No fields carry a watch flag in this grower scope.</p>'

    clear_text = (
        f"<strong>No watch flags:</strong> {e(', '.join(payload['clear_fields']))}."
        if payload.get("clear_fields")
        else ""
    )
    spray = payload.get("spray", {})
    spray_line = (
        f"{e(str(spray.get('season_label') or ''))}: "
        f"{spray['season_days']:.1f} weather-suitable spray days in the Apr–Oct season"
        if spray.get("season_days") is not None
        else e(str(spray.get("season_label") or "No spray-day data"))
    )
    if spray.get("best_month"):
        spray_line += f"; best month {e(str(spray['best_month']))} ({spray['best_month_days']:.1f} days/month)"
    spray_line += "."

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Grower check-in — {e(payload['grower_name'])}</title>
<style>
  :root {{ --ink:#1e2d23; --muted:#5f7064; --line:#dbe3da; --green:#27523b; --green-soft:#eef4ed; --amber:#a96d16; --red:#9e3d2c; --blue:#2c6e8f; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:#f3f5ef; color:var(--ink); font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; font-size:11px; line-height:1.42; }}
  .checkin-page {{ width:8.5in; max-width:100%; margin:18px auto; padding:24px 26px 20px; background:#fff; border:1px solid var(--line); box-shadow:0 8px 24px rgba(20,40,28,.08); }}
  .checkin-top {{ display:flex; justify-content:space-between; gap:16px; align-items:flex-start; border-bottom:2px solid var(--green); padding-bottom:9px; margin-bottom:10px; }}
  .eyebrow {{ margin:0 0 2px; font-size:8.5px; font-weight:750; letter-spacing:.13em; text-transform:uppercase; color:var(--green); }}
  h1 {{ margin:0; font-size:20px; letter-spacing:-.02em; line-height:1.12; }}
  .subtitle {{ margin:3px 0 0; color:var(--muted); font-size:10px; }}
  .meta {{ text-align:right; color:var(--muted); font-size:9.5px; white-space:nowrap; }}
  .stats {{ display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:7px; margin-bottom:9px; }}
  .stat {{ background:#f7faf5; border:1px solid #dfe8dc; border-radius:7px; padding:6px 8px; }}
  .stat span {{ display:block; font-size:7.5px; text-transform:uppercase; letter-spacing:.09em; color:var(--muted); font-weight:750; }}
  .stat strong {{ display:block; font-size:14px; line-height:1.2; }}
  .coverage {{ display:flex; flex-wrap:wrap; gap:6px 14px; align-items:center; margin:5px 0 8px; color:#34483a; font-size:9.8px; }}
  .flag-chip {{ display:inline-block; border:1px solid #d6e2d5; background:#eef4ed; color:#315b43; border-radius:999px; padding:1px 6px; margin:1px 3px 1px 0; font-size:8.7px; font-weight:650; }}
  .flag-chip b {{ margin-left:3px; }}
  .flag-chip small {{ display:block; margin-top:0; font-size:7.7px; font-weight:500; color:#486355; }}
  .sections {{ display:grid; grid-template-columns:1.25fr .75fr; gap:10px; margin-bottom:8px; }}
  .panel {{ border:1px solid var(--line); border-radius:8px; padding:8px 10px; background:#fbfcfa; }}
  .panel h2 {{ margin:0 0 4px; font-size:10px; text-transform:uppercase; letter-spacing:.09em; color:#3b5c47; }}
  .panel p {{ margin:0; font-size:9.5px; color:#34483a; }}
  .plan-zone {{ background:#e6f1e7; border-color:#bcd5be; color:#1f5839; }}
  .plan-simple {{ background:#fbf0df; border-color:#e5cfaa; color:#84520d; }}
  .flag-low_crop_health {{ background:#f9e9e4; border-color:#e7c1b5; color:#8d3a27; }}
  .flag-poor_drainage {{ background:#e9f1f6; border-color:#bfd5e2; color:#255d79; }}
  .flag-low_organic_matter {{ background:#fbf2dc; border-color:#e6d19e; color:#7b5510; }}
  .flag-low_soil_health {{ background:#f3ebf5; border-color:#d8c2de; color:#5d3d68; }}
  .watch-table {{ width:100%; border-collapse:collapse; table-layout:fixed; }}
  .watch-table th {{ text-align:left; font-size:8px; text-transform:uppercase; letter-spacing:.08em; color:#486355; padding:4px 5px; background:#edf4ec; border:1px solid #d7e2d6; }}
  .watch-table td {{ vertical-align:top; padding:5px; border:1px solid #dfe7dd; font-size:9px; }}
  .field-cell {{ width:16%; }}
  .flags-cell {{ width:38%; }}
  .plan-cell {{ width:21%; }}
  .next-cell {{ width:25%; }}
  .field-cell strong {{ display:block; font-size:10px; }}
  .field-cell small, .plan-cell small {{ display:block; color:var(--muted); font-size:7.8px; margin-top:2px; }}
  .plan {{ display:inline-block; border:1px solid #d6e2d5; border-radius:5px; padding:1px 5px; font-size:8.4px; font-weight:700; }}
  .partial {{ margin-top:2px; color:#84520d; font-size:7.8px; font-style:italic; }}
  .none {{ margin:8px 0; color:var(--muted); }}
  .clear {{ margin:4px 0 0; color:var(--muted); font-size:9px; }}
  .foot {{ margin-top:8px; padding-top:6px; border-top:1px solid var(--line); color:var(--muted); font-size:8px; line-height:1.4; }}
  @media print {{
    @page {{ size:letter portrait; margin:0.38in; }}
    body {{ background:#fff; font-size:9.6px; }}
    .checkin-page {{ width:auto; max-width:none; margin:0; padding:0; border:0; box-shadow:none; }}
  }}
</style>
</head>
<body>
<article class="checkin-page" data-grower="{e(payload['grower'])}">
  <header class="checkin-top">
    <div>
      <p class="eyebrow">My Farm Advisor · Grower check-in</p>
      <h1>{e(payload['grower_name'])}</h1>
      <p class="subtitle">{e(payload['state'])} · {payload['field_count']} fields · {payload['acres']:,.1f} acres · {e(payload['spray']['season_label'])}</p>
    </div>
    <div class="meta">Generated {e(payload['built_at'])}<br>One page per grower · printable</div>
  </header>
  <div class="stats">{cards_html}</div>
  <div class="coverage">
    <span><strong>Sampling rule:</strong> score ≥{threshold:g} → {e(zone_label)}; below → {e(simple_label)}.</span>
    <span><strong>NDVI coverage:</strong> {payload['ndvi_covered']} of {payload['field_count']} fields; {payload['partial_count']} field(s) scored soil-only and marked “{e(partial_label)}”.</span>
  </div>
  <div class="sections">
    <div class="panel">
      <h2>Watchlist flags</h2>
      <div>{flag_legend}</div>
    </div>
    <div class="panel">
      <h2>Spray window context</h2>
      <p>{spray_line} Weather is gridded at field centroids and these generic thresholds are a screening aid, not a product label or field-trafficability test.</p>
    </div>
  </div>
  {table_html}
  {f'<p class="clear">{clear_text}</p>' if clear_text else ''}
  <footer class="foot">
    Screening and decision support only. Check-in flags: low crop health = covered five-year mean peak NDVI &lt; {float(low_ndvi):.2f} (missing NDVI is unavailable, not low or healthy); low organic matter = field-average OM &lt; {float(low_om):.1f}%; poor drainage = poorly or very poorly drained; low soil score = Soil Health Score &lt; {float(low_sh):.0f}. Spray-day thresholds: wind ≤ {spray_thr.get('wind_ms_max', 4.5)} m/s, precipitation ≤ {spray_thr.get('precip_mm_max', 0.2)} mm, mean temperature {spray_thr.get('temp_c_min', 5)}–{spray_thr.get('temp_c_max', 30)}°C, RH ≤ {spray_thr.get('rh_pct_max', 90)}%. Verify with field scouting, current soil tests and local expertise.
  </footer>
</article>
</body>
</html>
"""
