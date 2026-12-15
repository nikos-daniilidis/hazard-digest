"""Command line interface: `fetch`, `list`, `plot`, `regions` and `hazards`."""

import argparse
import dataclasses
import json
import logging
import sys
from pathlib import Path

from hazard_digest.config import DEFAULT_CONFIG_PATH, HAZARD_TYPES, load_config
from hazard_digest.http import FetchError
from hazard_digest.plotting import OUTPUT_ROOT, plot_hazards
from hazard_digest.processing import process_thinkhazard
from hazard_digest.regions import list_regions
from hazard_digest.snapshots import CHANGES_FILE, SnapshotError, list_snapshots
from hazard_digest.sources.partial import PartialRecord
from hazard_digest.sources.thinkhazard import DEFAULT_PARTIAL_DIR, fetch_thinkhazard
from hazard_digest.sources.thinkhazard_snapshot import (
    SOURCE,
    load_thinkhazard,
    save_thinkhazard,
    summarise,
)
from hazard_digest.vocabulary import DEFAULT_SOURCE, hazard_names

DATA_DIR = Path("data")
logger = logging.getLogger(__name__)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hazard-digest")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("fetch", help="download ThinkHazard! data and save a snapshot")
    group = fetch.add_mutually_exclusive_group()
    group.add_argument("--update", action="store_true", help="resume the stored download")
    group.add_argument("--fresh", action="store_true", help="discard the stored download")
    fetch.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    commands.add_parser("list", help="list saved snapshots")
    plot = commands.add_parser("plot", help="draw hazard maps from a saved snapshot")
    plot.add_argument(
        "--region", action="append", metavar="ID", help="globe, a continent or ar6:<ACRONYM>; repeatable (default: globe)"
    )
    plot.add_argument("--hazard", nargs="+", metavar="TYPE", help="hazard types (default: all)")
    plot.add_argument("--snapshot", help="snapshot id (default: latest full-scope snapshot)")
    plot.add_argument("--out", type=Path, default=OUTPUT_ROOT, help=f"output root (default: {OUTPUT_ROOT})")
    plot.add_argument("--projection", help="any CRS pyproj accepts, replacing the default")
    plot.add_argument("--dpi", type=int, default=150)
    regions = commands.add_parser("regions", help="list the regions that can be plotted")
    regions.add_argument("--source", default=DEFAULT_SOURCE, help=f"data source (default: {DEFAULT_SOURCE})")
    hazards = commands.add_parser("hazards", help="list the hazard types of a data source")
    hazards.add_argument("--source", default=DEFAULT_SOURCE, help=f"data source (default: {DEFAULT_SOURCE})")
    return parser


def _fetch(args: argparse.Namespace) -> int:
    # Every snapshot stores all hazard types, whatever the config selects
    config = dataclasses.replace(load_config(args.config), hazard_types=HAZARD_TYPES)

    if PartialRecord.exists(DEFAULT_PARTIAL_DIR) and not (args.update or args.fresh):
        manifest = json.loads((DEFAULT_PARTIAL_DIR / "manifest.json").read_text())
        print(
            f"A stored download started at {manifest.get('started_at')} exists in "
            f"{DEFAULT_PARTIAL_DIR}. Nothing was requested or changed.\n"
            "Use --update to resume it, or --fresh to discard it and download again.",
            file=sys.stderr,
        )
        return 1

    result = fetch_thinkhazard(config, update=args.update, partial_dir=DEFAULT_PARTIAL_DIR)
    if not result.complete or result.data is None:
        print(
            f"Download incomplete: {len(result.missing_countries)} countries and "
            f"{len(result.missing_divisions)} divisions are missing. Nothing was saved. "
            "Run `hazard-digest fetch --update` to fetch them.",
            file=sys.stderr,
        )
        return 1

    saved = save_thinkhazard(result.data, result.record.started_at, DATA_DIR)
    result.record.clear()
    if not saved.created:
        print(f"No changes since {saved.snapshot.id}.")
        return 0
    print(f"Saved snapshot {saved.snapshot.id} in {saved.snapshot.path}")
    if saved.changes is not None:
        print(summarise(saved.changes))
        print(f"Full list: {saved.snapshot.path / CHANGES_FILE}")
    return 0


def _list() -> int:
    snapshots = list_snapshots(DATA_DIR / SOURCE)
    if not snapshots:
        print("No snapshots. Run `hazard-digest fetch` first.")
        return 0
    for snapshot in snapshots:
        details = snapshot.metadata.get("details", {})
        countries = snapshot.metadata["scope"].get("countries") or []
        print(
            f"{snapshot.id}  scope: {', '.join(countries) if countries else 'all'}  "
            f"divisions: {details.get('division_count', '?')}  "
            f"download started: {details.get('download_started_at', '?')}"
        )
    return 0


def _plot(args: argparse.Namespace) -> int:
    hazards = args.hazard or HAZARD_TYPES
    data = load_thinkhazard(DATA_DIR, snapshot_id=args.snapshot, hazard_types=hazards)
    processed = process_thinkhazard(data)
    report = processed.report
    logger.info(
        "processing: %d geometries repaired, %d hazard types with dropped rows",
        report.repaired_geometries,
        len(report.dropped_boundaries) + len(report.dropped_levels),
    )
    files = plot_hazards(
        processed,
        regions=args.region or ["globe"],
        hazard_types=hazards,
        out_dir=args.out,
        projection=args.projection,
        dpi=args.dpi,
    )
    for file in files:
        print(file)
    return 0


def _regions(args: argparse.Namespace) -> int:
    for region in list_regions(args.source):
        print(f"{region.id}\t{region.name}\t{region.kind}")
    return 0


def _hazards(args: argparse.Namespace) -> int:
    for code, name in hazard_names(args.source).items():
        print(f"{code}\t{name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface.

    Args:
        argv: Arguments without the program name; defaults to `sys.argv`.

    Returns:
        Exit code: 0 success, 1 incomplete download or error, 2 bad
        arguments, 130 interrupted.
    """
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exit:
        return exit.code if isinstance(exit.code, int) else 2
    try:
        if args.command == "fetch":
            return _fetch(args)
        if args.command == "plot":
            return _plot(args)
        if args.command == "regions":
            return _regions(args)
        return _hazards(args) if args.command == "hazards" else _list()
    except KeyboardInterrupt:
        print("Interrupted; stored responses are kept.", file=sys.stderr)
        return 130
    except (FetchError, SnapshotError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
