"""Export the Row Crop Intelligence dashboard as a standalone static HTML site.

The live dashboard is a Dash app, which requires a Python server. This module
renders the same layout, Plotly charts, tables and grower check-ins into one
self-contained HTML file (plus optional printable check-in pages) that can be
opened directly or hosted on a static service such as GitHub Pages.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from dash import html

from dashboard_app import (
    DashboardData,
    _layout,
    _sampling_table_columns,
    _table_columns,
    filter_view,
)
from dashboard_charts import (
    MAP_METRICS,
    build_actions,
    build_climate_insight,
    build_climate_snapshot_figure,
    build_context_insight,
    build_climate_trend_figure,
    build_crop_mix_figure,
    build_findings,
    build_map_figure,
    build_map_insight,
    build_ndvi_figure,
    build_ndvi_insight,
    build_sampling_figure,
    build_sampling_insight,
    build_sampling_records,
    build_soil_component_figure,
    build_soil_scatter_figure,
    build_spray_figure,
    build_spray_insight,
    build_table_records,
    compute_kpis,
)
from dashboard_checkin import build_checkin_payloads
from dashboard_components import (
    action_list,
    checkin_pages,
    finding_list,
    kpi_grid,
    mini_stat_grid,
    soil_detail_card,
)

_VOID_TAGS = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
_TAG_OVERRIDES = {
    "Thead": "thead",
    "Tbody": "tbody",
    "Tfoot": "tfoot",
    "Colgroup": "colgroup",
    "Col": "col",
    "H1": "h1",
    "H2": "h2",
    "H3": "h3",
    "H4": "h4",
    "H5": "h5",
    "H6": "h6",
    "Figcaption": "figcaption",
    "Blockquote": "blockquote",
    "Hgroup": "hgroup",
    "Noscript": "noscript",
    "Textarea": "textarea",
}
_ATTR_OVERRIDES = {
    "className": "class",
    "htmlFor": "for",
    "colSpan": "colspan",
    "rowSpan": "rowspan",
    "tabIndex": "tabindex",
    "acceptCharset": "accept-charset",
    "httpEquiv": "http-equiv",
}


def _esc(value: Any) -> str:
    return html_lib.escape(str(value), quote=True)


def _style_css(style: Any) -> str:
    if not isinstance(style, dict):
        return ""
    parts: list[str] = []
    for key, value in style.items():
        if value is None:
            continue
        name = str(key)
        if not name.startswith("--"):
            name = re.sub(r"([A-Z])", lambda m: "-" + m.group(1).lower(), name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if name not in {"opacity", "z-index", "font-weight", "line-height", "flex", "flex-grow", "flex-shrink", "order"}:
                value = f"{value}px"
        parts.append(f"{name}:{value}")
    return ";".join(parts)


def _tag_name(type_name: str) -> str:
    if type_name in _TAG_OVERRIDES:
        return _TAG_OVERRIDES[type_name]
    return re.sub(r"(?<!^)(?=[A-Z])", "-", type_name).lower()


def render_component(node: Any) -> str:
    """Recursively convert Dash HTML components to plain HTML strings."""
    if node is None or node is True or node is False:
        return ""
    if isinstance(node, str):
        return html_lib.escape(node)
    if isinstance(node, (int, float)):
        return _esc(node)
    if isinstance(node, (list, tuple)):
        return "".join(render_component(item) for item in node)
    if not hasattr(node, "to_plotly_json"):
        return html_lib.escape(str(node))

    payload = node.to_plotly_json()
    namespace = payload.get("namespace", "")
    type_name = payload.get("type", "")
    props = payload.get("props") or {}

    if namespace == "dash_core_components" and type_name == "Graph":
        graph_id = props.get("id", "")
        style = _style_css(props.get("style") or {})
        return (
            f'<div id="{_esc(graph_id)}" class="static-graph" '
            f'style="{style};width:100%"></div>'
        )

    if namespace == "dash_core_components" and type_name == "Dropdown":
        select_id = props.get("id", "")
        options = props.get("options") or []
        selected = props.get("value")
        option_html = []
        for option in options:
            if isinstance(option, dict):
                value = option.get("value", "")
                label = option.get("label", value)
            else:
                value = label = option
            selected_attr = " selected" if str(value) == str(selected) else ""
            option_html.append(
                f'<option value="{_esc(value)}"{selected_attr}>{_esc(label)}</option>'
            )
        return (
            f'<select id="{_esc(select_id)}" class="static-select">'
            + "".join(option_html)
            + "</select>"
        )

    if namespace == "dash_table" and type_name == "DataTable":
        table_id = props.get("id", "")
        return f'<div id="{_esc(table_id)}" class="static-datatable"></div>'

    if namespace == "dash_html_components":
        tag = _tag_name(type_name)
        attrs: list[str] = []
        for key, value in props.items():
            if key == "children" or value is None or value is True or value is False:
                continue
            if key == "style":
                css = _style_css(value)
                if css:
                    attrs.append(f'style="{_esc(css)}"')
                continue
            if key == "key":
                continue
            attr_name = _ATTR_OVERRIDES.get(key, key)
            if attr_name == "href" and isinstance(value, str) and value.startswith("/printable-checkin/"):
                slug = value.rsplit("/", 1)[-1]
                value = f"checkins/{slug}_checkin.html"
            attrs.append(f'{attr_name}="{_esc(value)}"')
        attr_text = (" " + " ".join(attrs)) if attrs else ""
        if tag in _VOID_TAGS:
            return f"<{tag}{attr_text}>"
        children = render_component(props.get("children"))
        return f"<{tag}{attr_text}>{children}</{tag}>"

    # Unknown Dash component: render visible children rather than dropping them.
    return render_component(props.get("children"))


def _fig_payload(figure: Any) -> dict[str, Any]:
    return json.loads(figure.to_json())


def _lowest_field_dict(fields_scope: Any) -> dict[str, Any]:
    lowest = fields_scope.loc[fields_scope["soil_health_score"].idxmin()]
    return {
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


def build_static_payload(data: DashboardData) -> dict[str, Any]:
    """Precompute every grower/year/metric dashboard state for client-side use."""
    growers = ["all"] + data.grower_order
    years = ["all"] + [str(year) for year in data.years]
    payload: dict[str, Any] = {
        "growers": [
            {
                "value": "all",
                "label": "All growers in this build",
            }
        ],
        "years": [{"value": "all", "label": "5-year average"}]
        + [{"value": str(y), "label": f"{y} growing season"} for y in data.years]
        + [],
        "metrics": [
            {"value": key, "label": cfg["label"]} for key, cfg in MAP_METRICS.items()
        ],
        "defaultMetric": "mixed_field_score",
        "checkinFiles": {},
        "scopes": {},
    }
    for slug in data.grower_order:
        payload["growers"].append({"value": slug, "label": data.grower_display(slug)})
    if len(data.grower_order) == 1:
        payload["growers"] = [
            {"value": "all", "label": f"{data.manifest['scope']['label']} — all fields"}
        ]

    checkin_dir = Path(data.artifact_dir) / "checkins"
    if checkin_dir.exists():
        for checkin_path in sorted(checkin_dir.glob("*_checkin.html")):
            slug = checkin_path.name[: -len("_checkin.html")]
            payload["checkinFiles"][slug] = checkin_path.read_text(encoding="utf-8")

    for grower_value in growers:
        fields_grower, _ = filter_view(data, grower_value, "all")
        sampling = build_sampling_insight(data, fields_grower)
        ndvi = build_ndvi_insight(data, fields_grower)
        map_figs: dict[str, Any] = {}
        map_insights: dict[str, str] = {}
        for metric in MAP_METRICS:
            map_figs[metric] = _fig_payload(build_map_figure(data, fields_grower, metric))
            insight = build_map_insight(data, fields_grower, metric)
            map_insights[metric] = (
                f"<strong>{_esc(insight['label'])}: </strong>{_esc(insight['text'])}"
            )

        grower_payload = {
            "soilFig": _fig_payload(build_soil_component_figure(data, fields_grower)),
            "soilScatterFig": _fig_payload(build_soil_scatter_figure(data, fields_grower)),
            "cropMixFig": _fig_payload(build_crop_mix_figure(data, fields_grower)),
            "samplingFig": _fig_payload(build_sampling_figure(data, fields_grower)),
            "ndviFig": _fig_payload(build_ndvi_figure(data, fields_grower)),
            "soilDetail": render_component(
                soil_detail_card(
                    _lowest_field_dict(fields_grower),
                    data.grower_display(str(fields_grower.iloc[0]["grower"])),
                )
            ),
            "samplingStats": render_component(mini_stat_grid(sampling["stats"])),
            "samplingInsight": html_lib.escape(str(sampling["text"])),
            "samplingColumns": _sampling_table_columns(),
            "samplingRecords": build_sampling_records(fields_grower),
            "ndviStats": render_component(mini_stat_grid(ndvi["stats"])),
            "ndviInsight": html_lib.escape(str(ndvi["text"])),
            "fieldColumns": _table_columns(),
            "fieldRecords": build_table_records(fields_grower),
            "mapFigs": map_figs,
            "mapInsights": map_insights,
        }

        year_payloads: dict[str, Any] = {}
        for year_text in years:
            fields_scope, year = filter_view(data, grower_value, year_text)
            cards, note = compute_kpis(data, fields_scope, year)
            findings = build_findings(data, fields_scope, year)
            actions = build_actions(data, fields_scope, year)
            context = build_context_insight(data, fields_scope, year)
            climate = build_climate_insight(data, fields_scope, year)
            spray = build_spray_insight(data, fields_scope, year)
            checkins = checkin_pages(
                build_checkin_payloads(
                    fields_scope, data.spray_monthly, data.manifest, year=year
                ),
                data.manifest,
                data.artifact_dir,
            )
            year_payloads[year_text] = {
                "kpi": render_component(kpi_grid(cards)),
                "note": html_lib.escape(str(note)),
                "findings": render_component(finding_list(findings)),
                "actions": render_component(action_list(actions)),
                "context": render_component(finding_list(context)),
                "climateTrendFig": _fig_payload(
                    build_climate_trend_figure(data, fields_scope, year)
                ),
                "climateSnapshotFig": _fig_payload(
                    build_climate_snapshot_figure(data, fields_scope, year)
                ),
                "climateStats": render_component(mini_stat_grid(climate["stats"])),
                "climateInsight": html_lib.escape(str(climate["text"])),
                "sprayFig": _fig_payload(build_spray_figure(data, fields_scope, year)),
                "sprayStats": render_component(mini_stat_grid(spray["stats"])),
                "sprayInsight": html_lib.escape(str(spray["text"])),
                "checkins": render_component(checkins),
            }

        payload["scopes"][grower_value] = {
            "grower": grower_payload,
            "years": year_payloads,
        }
    return payload


_STATIC_CSS = """
/* Static export additions: native selects, HTML tables and Plotly containers */
.static-select {
  width: 100%;
  min-height: 38px;
  padding: 7px 10px;
  border: 1px solid #dbe3da;
  border-radius: 8px;
  background: #ffffff;
  color: var(--ink);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.static-graph { width: 100%; min-height: 280px; }
.static-datatable { width: 100%; overflow-x: auto; }
.static-table-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 12px 8px;
  border-bottom: 1px solid #e3eae1;
  background: #f8fbf7;
}
.static-table-search {
  min-width: 190px;
  padding: 6px 9px;
  border: 1px solid #dbe3da;
  border-radius: 7px;
  background: #ffffff;
  color: var(--ink);
  font: inherit;
  font-size: 11.5px;
}
.static-table-count { font-size: 11px; color: var(--muted); margin-left: auto; }
.static-data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 11.5px;
  color: #263c2f;
}
.static-data-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 7px 9px;
  border: 1px solid #dbe3da;
  background: #edf4ec;
  color: #2b4a37;
  font-size: 11px;
  font-weight: 700;
  text-align: left;
  white-space: normal;
  cursor: pointer;
  user-select: none;
}
.static-data-table th:hover { background: #e1eee0; }
.static-data-table td {
  padding: 7px 9px;
  border: 1px solid #e3eae1;
  text-align: left;
  vertical-align: top;
  white-space: normal;
}
.static-data-table tbody tr:nth-child(even) td { background: #fbfdfb; }
.static-data-table tbody tr:hover td { background: #f1f8f0; }
.static-sort { color: #5c7966; font-size: 9px; margin-left: 4px; }
.static-empty { padding: 16px; color: var(--muted); font-size: 12px; }
.checkin-print-row a { word-break: break-word; }
@media print { .static-table-search, .static-table-controls { display: none; } }
"""

_APP_JS = r"""
(function () {
  'use strict';
  const DATA = JSON.parse(document.getElementById('dashboard-data').textContent);
  const state = { grower: 'all', year: 'all', metric: DATA.defaultMetric || 'mixed_field_score' };
  const tableState = {};
  let lastTableGrower = null;

  function applyHtml(id, html) {
    const el = document.getElementById(id);
    if (el) el.innerHTML = html || '';
  }

  function renderChart(id, fig) {
    const el = document.getElementById(id);
    if (!el || !fig || !window.Plotly) return;
    const layout = fig.layout || {};
    if (layout.height) el.style.height = layout.height + 'px';
    if (!el.style.width) el.style.width = '100%';
    const config = { displayModeBar: false, responsive: true };
    window.Plotly.react(el, fig.data || [], layout, config);
  }

  function escapeHtml(value) {
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function formatValue(col, value) {
    if (value === null || value === undefined || value === '') return '—';
    if (col.type !== 'numeric') return escapeHtml(value);
    const number = Number(value);
    if (!isFinite(number)) return escapeHtml(value);
    const spec = (col.format && col.format.specifier) || '';
    if (spec.indexOf('d') !== -1) return String(Math.round(number));
    const match = spec.match(/\.(\d+)f/);
    const digits = match ? parseInt(match[1], 10) : 1;
    if (spec.indexOf(',') !== -1) {
      return number.toLocaleString('en-US', {
        minimumFractionDigits: digits, maximumFractionDigits: digits
      });
    }
    return number.toFixed(digits);
  }

  function compareValues(a, b, col) {
    const emptyA = a === null || a === undefined || a === '';
    const emptyB = b === null || b === undefined || b === '';
    if (emptyA && emptyB) return 0;
    if (emptyA) return 1;
    if (emptyB) return -1;
    if (col && col.type === 'numeric') {
      const na = Number(a), nb = Number(b);
      if (isFinite(na) && isFinite(nb)) return na - nb;
    }
    return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' });
  }

  function ensureTableShell(containerId, columns, records) {
    const container = document.getElementById(containerId);
    if (!container) return null;
    if (!tableState[containerId]) {
      tableState[containerId] = { sortId: null, sortDir: 1, query: '' };
    }
    if (!container.querySelector('.static-data-table')) {
      const controls = document.createElement('div');
      controls.className = 'static-table-controls';
      const input = document.createElement('input');
      input.className = 'static-table-search';
      input.type = 'search';
      input.placeholder = 'Search table…';
      input.setAttribute('aria-label', 'Search table');
      const count = document.createElement('span');
      count.className = 'static-table-count';
      controls.appendChild(input);
      controls.appendChild(count);
      const table = document.createElement('table');
      table.className = 'static-data-table';
      const thead = document.createElement('thead');
      const tbody = document.createElement('tbody');
      table.appendChild(thead);
      table.appendChild(tbody);
      container.innerHTML = '';
      container.appendChild(controls);
      container.appendChild(table);
      input.addEventListener('input', function () {
        tableState[containerId].query = input.value || '';
        drawTable(containerId, columns, records);
      });
      thead.addEventListener('click', function (event) {
        const th = event.target.closest('th');
        if (!th) return;
        const id = th.getAttribute('data-id');
        const st = tableState[containerId];
        if (st.sortId === id) {
          st.sortDir = -st.sortDir;
        } else {
          st.sortId = id;
          st.sortDir = 1;
        }
        drawTable(containerId, columns, records);
      });
    }
    return container;
  }

  function drawTable(containerId, columns, records) {
    const container = ensureTableShell(containerId, columns, records);
    if (!container) return;
    const st = tableState[containerId];
    const query = (st.query || '').trim().toLowerCase();
    let rows = records.slice();
    if (query) {
      rows = rows.filter(function (row) {
        return columns.some(function (col) {
          const value = row[col.id];
          return value !== null && value !== undefined && String(value).toLowerCase().indexOf(query) !== -1;
        });
      });
    }
    if (st.sortId) {
      const col = columns.find(function (item) { return item.id === st.sortId; });
      rows.sort(function (a, b) {
        return compareValues(a[st.sortId], b[st.sortId], col) * st.sortDir;
      });
    }
    const thead = container.querySelector('thead');
    const tbody = container.querySelector('tbody');
    thead.innerHTML = '<tr>' + columns.map(function (col) {
      const mark = st.sortId === col.id ? (st.sortDir > 0 ? '▲' : '▼') : '';
      return '<th data-id="' + escapeHtml(col.id) + '">' + escapeHtml(col.name) +
        '<span class="static-sort">' + mark + '</span></th>';
    }).join('') + '</tr>';
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="' + columns.length + '" class="static-empty">No rows match this search.</td></tr>';
    } else {
      tbody.innerHTML = rows.map(function (row) {
        return '<tr>' + columns.map(function (col) {
          return '<td>' + formatValue(col, row[col.id]) + '</td>';
        }).join('') + '</tr>';
      }).join('');
    }
    const count = container.querySelector('.static-table-count');
    if (count) count.textContent = rows.length + ' of ' + records.length + ' fields';
  }

  function updateView(forceTables) {
    const scope = DATA.scopes[state.grower] || DATA.scopes.all;
    const grower = scope.grower;
    const year = scope.years[state.year] || scope.years.all;

    renderChart('soil-figure', grower.soilFig);
    renderChart('soil-scatter-figure', grower.soilScatterFig);
    renderChart('crop-mix-figure', grower.cropMixFig);
    renderChart('sampling-figure', grower.samplingFig);
    renderChart('ndvi-figure', grower.ndviFig);
    applyHtml('soil-detail', grower.soilDetail);
    applyHtml('sampling-stats', grower.samplingStats);
    applyHtml('sampling-insight', grower.samplingInsight);
    applyHtml('ndvi-stats', grower.ndviStats);
    applyHtml('ndvi-insight', grower.ndviInsight);

    applyHtml('kpi-grid', year.kpi);
    applyHtml('scope-note', year.note);
    applyHtml('findings-list', year.findings);
    applyHtml('actions-list', year.actions);
    applyHtml('context-list', year.context);
    renderChart('climate-trend-figure', year.climateTrendFig);
    renderChart('climate-snapshot-figure', year.climateSnapshotFig);
    applyHtml('climate-stats', year.climateStats);
    applyHtml('climate-insight', year.climateInsight);
    renderChart('spray-figure', year.sprayFig);
    applyHtml('spray-stats', year.sprayStats);
    applyHtml('spray-insight', year.sprayInsight);
    applyHtml('checkin-pages', year.checkins);

    const metric = grower.mapFigs[state.metric] ? state.metric : DATA.defaultMetric;
    renderChart('map-figure', grower.mapFigs[metric]);
    applyHtml('map-insight', grower.mapInsights[metric]);

    if (forceTables || lastTableGrower !== state.grower) {
      tableState['sampling-table'] = { sortId: null, sortDir: 1, query: '' };
      tableState['field-table'] = { sortId: null, sortDir: 1, query: '' };
      const samplingEl = document.getElementById('sampling-table');
      const fieldEl = document.getElementById('field-table');
      if (samplingEl) samplingEl.innerHTML = '';
      if (fieldEl) fieldEl.innerHTML = '';
      drawTable('sampling-table', grower.samplingColumns, grower.samplingRecords);
      drawTable('field-table', grower.fieldColumns, grower.fieldRecords);
      lastTableGrower = state.grower;
    }
  }

  function init() {
    const growerSelect = document.getElementById('scope-grower');
    const yearSelect = document.getElementById('scope-year');
    const metricSelect = document.getElementById('map-metric');
    if (growerSelect) {
      growerSelect.addEventListener('change', function (event) {
        state.grower = event.target.value;
        updateView(true);
      });
    }
    if (yearSelect) {
      yearSelect.addEventListener('change', function (event) {
        state.year = event.target.value;
        updateView(false);
      });
    }
    if (metricSelect) {
      metricSelect.addEventListener('change', function (event) {
        state.metric = event.target.value;
        updateView(false);
      });
    }
    document.addEventListener('click', function (event) {
      const link = event.target.closest('.checkin-print-link');
      if (!link) return;
      const href = link.getAttribute('href') || '';
      const match = href.match(/checkins\/([^/]+)_checkin\.html$/);
      if (!match) return;
      const html = DATA.checkinFiles && DATA.checkinFiles[match[1]];
      if (!html) return;
      event.preventDefault();
      const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
      const win = window.open(url, '_blank');
      if (!win) {
        const a = document.createElement('a');
        a.href = url;
        a.download = match[1] + '_checkin.html';
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
      window.setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
    });
    updateView(true);
    window.addEventListener('resize', function () {
      document.querySelectorAll('.static-graph').forEach(function (el) {
        if (window.Plotly && el.data) window.Plotly.Plots.resize(el);
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
"""


def export_static_dashboard(
    artifact_dir: str | Path,
    output_dir: str | Path | None = None,
) -> Path:
    """Write a self-contained dashboard HTML file and printable check-ins.

    Returns the path to the generated ``index.html``.
    """
    data = DashboardData.load(artifact_dir)
    artifact_path = Path(artifact_dir).expanduser().resolve()
    static_dir = (
        Path(output_dir).expanduser().resolve()
        if output_dir is not None
        else artifact_path / "static"
    )
    static_dir.mkdir(parents=True, exist_ok=True)

    assets_dir = Path(__file__).resolve().parent / "assets"
    base_css = (assets_dir / "theme.css").read_text(encoding="utf-8")
    cards_css = (assets_dir / "cards.css").read_text(encoding="utf-8")
    plotly_js_path = Path(__import__("plotly").__file__).resolve().parent / "package_data" / "plotly.min.js"
    plotly_js = plotly_js_path.read_text(encoding="utf-8")

    layout_html = render_component(_layout(data))
    payload = build_static_payload(data)
    data_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Row Crop Intelligence Dashboard · My Farm Advisor</title>
<style>
{base_css}
{cards_css}
{_STATIC_CSS}
</style>
</head>
<body>
{layout_html}
<script id="dashboard-data" type="application/json">{data_json}</script>
<script>
{plotly_js}
</script>
<script>
{_APP_JS}
</script>
</body>
</html>
"""
    index_path = static_dir / "index.html"
    index_path.write_text(document, encoding="utf-8")
    (static_dir / "row-crop-intelligence-dashboard.html").write_text(document, encoding="utf-8")

    checkin_source = artifact_path / "checkins"
    checkin_target = static_dir / "checkins"
    if checkin_source.exists():
        checkin_target.mkdir(parents=True, exist_ok=True)
        for source in sorted(checkin_source.glob("*.html")):
            shutil.copy2(source, checkin_target / source.name)

    return index_path
