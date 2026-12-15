"""Save and load ThinkHazard! data as snapshots.

Files are canonical: the same data always gives the same bytes. Rows and
features are sorted by (division_code, country_code); coordinates are rounded
to 6 decimals without repairing geometry.
"""

import io
import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

import geopandas
import numpy
import pandas
import shapely
from shapely.geometry import shape

from hazard_digest.config import HAZARD_TYPES
from hazard_digest.snapshots import (
    SaveResult,
    Snapshot,
    SnapshotError,
    latest_snapshot,
    list_snapshots,
    read_snapshot,
    save_snapshot,
)
from hazard_digest.sources.thinkhazard import ThinkHazardData

SOURCE = "thinkhazard"
BOUNDARIES_FILE = "boundaries.geojson"
_DIVISION_COLUMNS = ["division_code", "division_name", "country_code", "country_name"]
_CSV_COLUMNS = [*_DIVISION_COLUMNS, "hazard_level"]
_DECIMALS = 6


def _csv_name(hazard: str) -> str:
    return f"hazard_level_{hazard}.csv"


def _sorted(table: pandas.DataFrame) -> pandas.DataFrame:
    return table.sort_values(["division_code", "country_code"], kind="stable")


def _round_geometry(geometry: Any) -> Any:
    """Round coordinates pointwise, avoiding -0.0; no repair or simplification."""
    rounded = shapely.transform(geometry, lambda c: numpy.round(c, _DECIMALS) + 0.0)
    return json.loads(shapely.to_geojson(rounded))


def serialise(data: ThinkHazardData) -> dict[str, bytes]:
    """Turn a complete download into canonical files.

    Args:
        data: Download with all 11 hazard types.

    Returns:
        File name to content.

    Raises:
        ValueError: A hazard type is missing.
    """
    missing = [h for h in HAZARD_TYPES if h not in data.hazards]
    if missing:
        raise ValueError(f"Cannot save without hazard types: {', '.join(missing)}")

    files: dict[str, bytes] = {}
    for hazard in HAZARD_TYPES:
        table = _sorted(data.hazards[hazard])[_CSV_COLUMNS]
        files[_csv_name(hazard)] = table.to_csv(
            index=False, lineterminator="\n"
        ).encode("utf-8")

    boundaries = _sorted(data.boundaries)
    lines = []
    for row in boundaries.itertuples(index=False):
        geometry = row.geometry
        lines.append(
            json.dumps(
                {
                    "type": "Feature",
                    "properties": {c: str(getattr(row, c)) for c in _DIVISION_COLUMNS},
                    "geometry": None
                    if geometry is None or pandas.isna(geometry)
                    else _round_geometry(geometry),
                },
                separators=(",", ":"),
                ensure_ascii=False,
            )
        )
    files[BOUNDARIES_FILE] = (
        '{"type":"FeatureCollection","features":[\n'
        + ",\n".join(lines)
        + "\n]}\n"
    ).encode("utf-8")
    return files


def _read_csv(content: bytes) -> pandas.DataFrame:
    return pandas.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)


def _read_features(content: bytes) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = json.loads(content)["features"]
    return features


def _key(properties: dict[str, str]) -> tuple[str, str]:
    return properties["country_code"], properties["division_code"]


def _divisions(files: dict[str, bytes]) -> dict[tuple[str, str], dict[str, Any]]:
    """Index stored files by (country_code, division_code)."""
    divisions: dict[tuple[str, str], dict[str, Any]] = {}

    def entry(key: tuple[str, str]) -> dict[str, Any]:
        return divisions.setdefault(key, {"levels": {}})

    for feature in _read_features(files[BOUNDARIES_FILE]):
        item = entry(_key(feature["properties"]))
        item["division_name"] = feature["properties"]["division_name"]
        item["country_name"] = feature["properties"]["country_name"]
        item["geometry"] = json.dumps(feature["geometry"])
    for hazard in HAZARD_TYPES:
        for row in _read_csv(files[_csv_name(hazard)]).to_dict("records"):
            item = entry(_key({str(k): v for k, v in row.items()}))
            item.setdefault("division_name", row["division_name"])
            item.setdefault("country_name", row["country_name"])
            item["levels"][hazard] = row["hazard_level"]
    return divisions


def _order(key: tuple[str, str]) -> tuple[str, str]:
    return key[1], key[0]


def compare(
    old_files: dict[str, bytes], new_files: dict[str, bytes]
) -> dict[str, Any]:
    """Build the change report between two sets of stored files.

    Divisions are matched on (country_code, division_code); added and removed
    divisions are not repeated in the other lists.
    """
    old, new = _divisions(old_files), _divisions(new_files)

    def ident(key: tuple[str, str]) -> dict[str, str]:
        return {"country_code": key[0], "division_code": key[1]}

    def described(division: dict[str, Any], key: tuple[str, str]) -> dict[str, str]:
        return {**ident(key), "division_name": division["division_name"]}

    report: dict[str, Any] = {
        "added": [described(new[k], k) for k in sorted(new.keys() - old.keys(), key=_order)],
        "removed": [described(old[k], k) for k in sorted(old.keys() - new.keys(), key=_order)],
        "renamed": [],
        "level_changes": [],
        "boundaries_changed": [],
    }
    for key in sorted(old.keys() & new.keys(), key=_order):
        before, after = old[key], new[key]
        names = ("division_name", "country_name")
        if any(before[n] != after[n] for n in names):
            changed = [n for n in names if before[n] != after[n]]
            report["renamed"].append(
                {
                    **ident(key),
                    "old": {n: before[n] for n in changed},
                    "new": {n: after[n] for n in changed},
                }
            )
        for hazard in HAZARD_TYPES:
            if before["levels"].get(hazard) != after["levels"].get(hazard):
                report["level_changes"].append(
                    {
                        **described(after, key),
                        "hazard_type": hazard,
                        "old": before["levels"].get(hazard),
                        "new": after["levels"].get(hazard),
                    }
                )
        if before.get("geometry") != after.get("geometry"):
            report["boundaries_changed"].append(described(after, key))
    return report


def summarise(changes: dict[str, Any]) -> str:
    """Describe a change report in a few lines."""
    per_hazard: dict[str, int] = {}
    for change in changes["level_changes"]:
        per_hazard[change["hazard_type"]] = per_hazard.get(change["hazard_type"], 0) + 1
    lines = [
        f"Changes since {changes['previous']}:",
        f"  added divisions:     {len(changes['added'])}",
        f"  removed divisions:   {len(changes['removed'])}",
        f"  renamed:             {len(changes['renamed'])}",
        f"  level changes:       {len(changes['level_changes'])}",
    ]
    lines += [f"    {hazard}: {count}" for hazard, count in sorted(per_hazard.items())]
    lines.append(f"  boundaries changed:  {len(changes['boundaries_changed'])}")
    return "\n".join(lines)


def save_thinkhazard(
    data: ThinkHazardData,
    download_started_at: datetime,
    data_dir: str | Path = Path("data"),
    now: datetime | None = None,
) -> SaveResult:
    """Save a complete download as a snapshot.

    Args:
        data: The download, with all 11 hazard types.
        download_started_at: When the download began (it may be saved later).
        data_dir: Directory holding one subdirectory per source.
        now: Save time; defaults to the current time (settable for tests).

    Returns:
        The snapshot; `created` is False if the data is unchanged.
    """
    info = data.source_info
    details = {
        "download_started_at": download_started_at.isoformat(),
        "base_url": info["base_url"],
        "hazard_types": list(HAZARD_TYPES),
        "extra_country_codes": list(info["extra_country_codes"]),
        "country_count": info["country_count"],
        "request_count": info["request_count"],
        "division_count": len(data.boundaries),
    }
    return save_snapshot(
        Path(data_dir) / SOURCE,
        serialise(data),
        SOURCE,
        {"countries": sorted(info["countries"])},
        details,
        compare=compare,
        now=now,
    )


def load_thinkhazard(
    data_dir: str | Path = Path("data"),
    snapshot_id: str | None = None,
    countries: Iterable[str] = (),
    hazard_types: Iterable[str] = HAZARD_TYPES,
) -> ThinkHazardData:
    """Load a snapshot.

    Args:
        data_dir: Directory holding one subdirectory per source.
        snapshot_id: Snapshot to load whatever its scope; by default the
            latest one of the scope given by `countries`.
        countries: Scope to look for; empty means the all-country scope.
        hazard_types: Hazard types to load.

    Returns:
        The data; `source_info` includes `snapshot_id`.

    Raises:
        SnapshotError: No matching snapshot, or a file was modified.
        ValueError: Unknown hazard type.
    """
    hazard_types = list(hazard_types)
    unknown = [h for h in hazard_types if h not in HAZARD_TYPES]
    if unknown:
        raise ValueError(f"Unknown hazard types: {', '.join(unknown)}")

    source_dir = Path(data_dir) / SOURCE
    snapshot: Snapshot | None
    if snapshot_id is not None:
        snapshot = next((s for s in list_snapshots(source_dir) if s.id == snapshot_id), None)
        if snapshot is None:
            raise SnapshotError(f"No snapshot {snapshot_id} in {source_dir}")
    else:
        scope = {"countries": sorted(countries)}
        snapshot = latest_snapshot(source_dir, scope)
        if snapshot is None:
            raise SnapshotError(
                f"No snapshot for scope {scope['countries'] or 'all countries'} in "
                f"{source_dir}. Run `hazard-digest fetch` first."
            )

    files = read_snapshot(snapshot)
    hazards = {h: _read_csv(files[_csv_name(h)]) for h in hazard_types}

    features = _read_features(files[BOUNDARIES_FILE])
    table = pandas.DataFrame(
        [{c: f["properties"][c] for c in _DIVISION_COLUMNS} for f in features],
        columns=_DIVISION_COLUMNS,
        dtype=str,
    )
    boundaries = geopandas.GeoDataFrame(
        table,
        geometry=[shape(f["geometry"]) if f["geometry"] else None for f in features],  # type: ignore[arg-type]
        crs="EPSG:4326",
    )

    details = snapshot.metadata["details"]
    source_info = {
        "base_url": details["base_url"],
        "hazard_types": hazard_types,
        "countries": list(snapshot.metadata["scope"]["countries"]),
        "extra_country_codes": list(details["extra_country_codes"]),
        "country_count": details["country_count"],
        "request_count": details["request_count"],
        "snapshot_id": snapshot.id,
    }
    return ThinkHazardData(hazards, boundaries, source_info)
