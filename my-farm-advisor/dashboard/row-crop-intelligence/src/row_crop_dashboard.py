#!/usr/bin/env python3
"""CLI for the grower-level Row Crop Intelligence dashboard skill.

Examples:
  python row_crop_dashboard.py --grower all --check-inputs
  python row_crop_dashboard.py --grower all --build
  python row_crop_dashboard.py --grower all --serve --port 8050
  python row_crop_dashboard.py --grower ia-grower-01 --build --serve
  python row_crop_dashboard.py --grower all --export-html
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from dashboard_data import (  # noqa: E402
    DataError,
    build_dashboard,
    count_ndvi_coverage,
    load_base_workspace,
    output_dir,
    print_input_report,
    resolve_data_root,
    resolve_growers,
)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build and run the grower-level Row Crop Intelligence dashboard. "
            "Reads the approved data-pipeline runtime; never modifies growers/."
        )
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Runtime root (default: DATA_PIPELINE_DATA_ROOT or ~/my-farm-advisor-runtime)",
    )
    parser.add_argument(
        "--grower",
        action="append",
        default=None,
        metavar="SLUG",
        help=(
            "Grower slug, comma-separated slugs, or 'all'. Repeatable. "
            "Default: all growers in the runtime. Each grower includes all its fields."
        ),
    )
    parser.add_argument(
        "--check-inputs",
        action="store_true",
        help="Validate boundary, weather, soil, crop, and optional NDVI inputs.",
    )
    parser.add_argument(
        "--build",
        action="store_true",
        help="Build dashboard tables, boundaries, and manifest in the runtime.",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Launch the Dash dashboard from the built runtime artifacts.",
    )
    parser.add_argument(
        "--export-html",
        action="store_true",
        help=(
            "Export a self-contained static HTML dashboard (plus printable check-ins) "
            "from the built runtime artifacts, for opening offline or hosting statically."
        ),
    )
    parser.add_argument(
        "--static-dir",
        default=None,
        help="Optional output directory for --export-html (default: <artifacts>/static).",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Dash bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8050, help="Dash port (default 8050)")
    parser.add_argument("--debug", action="store_true", help="Enable Dash debug mode")
    parser.add_argument("--version", action="version", version="row-crop-intelligence 1.1.0")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not (args.check_inputs or args.build or args.serve or args.export_html):
        print(
            "Nothing to do: pass --build, --serve, --export-html, or --check-inputs "
            "(for example --grower all --build).",
            file=sys.stderr,
        )
        return 2

    try:
        root = resolve_data_root(args.data_root)
        out: Path | None = None

        if args.check_inputs:
            base = load_base_workspace(root, args.grower)
            coverage = count_ndvi_coverage(base)
            print_input_report(base, coverage)
            if not (args.build or args.serve):
                return 0

        if args.build:
            out, manifest, _ = build_dashboard(root, args.grower)
            scope = manifest["scope"]
            coverage = manifest["coverage"]
            print(
                f"Built {manifest['skill']} v{manifest['version']} for "
                f"{scope['label']}: {scope['field_count']} fields, "
                f"{scope['total_acres']:,.1f} acres"
            )
            print(f"  Soil score mean: {manifest['key_metrics']['soil_health_score']['mean']:.1f}")
            print(
                "  NDVI coverage: "
                f"{coverage['fields_with_ndvi']}/{scope['field_count']} fields "
                f"({coverage['ndvi_scene_files']} scene files)"
            )
            print(f"  Output: {out}")
            if not args.serve and not args.export_html:
                return 0

        if args.export_html:
            if out is None:
                _, scope_slug = resolve_growers(root, args.grower)
                out = output_dir(root, scope_slug)
            if not (out / "manifest.json").exists():
                raise DataError(
                    f"no built dashboard artifacts at {out}; run with --build first"
                )
            from dashboard_static import export_static_dashboard

            index_path = export_static_dashboard(out, args.static_dir or (out / "static"))
            print(f"Exported static dashboard: {index_path}")
            print(f"  Standalone file: {index_path.parent / 'row-crop-intelligence-dashboard.html'}")
            if not args.serve:
                return 0

        if args.serve:
            if out is None:
                _, scope_slug = resolve_growers(root, args.grower)
                out = output_dir(root, scope_slug)
            if not (out / "manifest.json").exists():
                raise DataError(
                    f"no built dashboard artifacts at {out}; run with --build first"
                )
            from dashboard_app import create_app

            app = create_app(out)
            print(f"Serving Row Crop Intelligence Dashboard at http://{args.host}:{args.port}")
            print(f"  Artifacts: {out}")
            app.run(host=args.host, port=args.port, debug=args.debug)
        return 0
    except DataError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
