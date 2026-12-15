import copy
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import geopandas
import pandas
import pytest
import shapely
from shapely.geometry import Polygon

from hazard_digest.config import HAZARD_TYPES
from hazard_digest.snapshots import SnapshotError
from hazard_digest.sources.thinkhazard import ThinkHazardData
from hazard_digest.sources.thinkhazard_snapshot import (
    compare,
    load_thinkhazard,
    save_thinkhazard,
    serialise,
    summarise,
)
from datetime import datetime, timedelta, timezone

START = datetime(2026, 12, 14, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 15, 9, 30, tzinfo=timezone.utc)
SEC = timedelta(seconds=1)


def poly(x: float) -> Polygon:
    return Polygon([(x, 0), (x + 1, 0), (x + 1, 1), (x, 0)])


def make_data(countries: tuple[str, ...] = ()) -> ThinkHazardData:
    table = pandas.DataFrame(
        {
            "division_code": ["0", "10", "2"],
            "division_name": ["Zero", "Ünï Çode", "NA"],
            "country_code": ["5", "6", "6"],
            "country_name": ["Five", "Six", "Six"],
        }
    )
    hazards = {
        h: table.assign(hazard_level=["LOW", "MED", "no-data"]) for h in HAZARD_TYPES
    }
    boundaries = geopandas.GeoDataFrame(
        table.copy(),
        geometry=[poly(0.1234567891), None, poly(2)],  # type: ignore[arg-type]
        crs="EPSG:4326",
    )
    info = {
        "base_url": "https://x",
        "hazard_types": list(HAZARD_TYPES),
        "countries": list(countries),
        "extra_country_codes": ["1"],
        "country_count": 2,
        "request_count": 9,
    }
    return ThinkHazardData(hazards, boundaries, info)


def set_geometry(frame: geopandas.GeoDataFrame, row: int, value: Any) -> geopandas.GeoDataFrame:
    geometries = list(frame.geometry)
    geometries[row] = value
    return frame.set_geometry(geopandas.GeoSeries(geometries, index=frame.index, crs=frame.crs))


def edit_levels(data: ThinkHazardData, hazard: str, row: int, level: str) -> ThinkHazardData:
    hazards = {h: t.copy() for h, t in data.hazards.items()}
    hazards[hazard].loc[row, "hazard_level"] = level
    return replace(data, hazards=hazards)


def edit_boundaries(data: ThinkHazardData, row: int, value: Any) -> ThinkHazardData:
    return replace(data, boundaries=set_geometry(data.boundaries, row, value))


def test_canonical_shuffled_and_noise() -> None:
    data = make_data()
    order = [2, 0, 1]
    shuffled = ThinkHazardData(
        {h: t.iloc[order] for h, t in data.hazards.items()},
        data.boundaries.iloc[order],
        data.source_info,
    )
    assert serialise(shuffled) == serialise(data)

    noisy = set_geometry(data.boundaries, 0, poly(0.1234567891 + 1e-9))
    assert serialise(replace(data, boundaries=noisy)) == serialise(data)


def test_round_trip(tmp_path: Path) -> None:
    data = make_data()
    save_thinkhazard(data, START, tmp_path)
    loaded = load_thinkhazard(tmp_path)
    assert serialise(loaded) == serialise(data)
    assert list(loaded.hazards["FL"].division_code) == ["0", "10", "2"]
    assert list(loaded.hazards["FL"].division_name) == ["Zero", "Ünï Çode", "NA"]
    assert loaded.boundaries.crs is not None and loaded.boundaries.crs.to_epsg() == 4326
    assert loaded.boundaries.geometry.iloc[1] is None
    assert loaded.boundaries.geometry.iloc[0].equals_exact(poly(0.123457), 1e-9)
    assert loaded.source_info["snapshot_id"]


def test_invalid_geometry_stored_as_received(tmp_path: Path) -> None:
    bowtie = Polygon([(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)])
    assert not bowtie.is_valid
    data = edit_boundaries(make_data(), 0, bowtie)
    save_thinkhazard(data, START, tmp_path)
    loaded = load_thinkhazard(tmp_path)
    assert not loaded.boundaries.geometry.iloc[0].is_valid
    assert shapely.equals_exact(loaded.boundaries.geometry.iloc[0], bowtie, 1e-9)


def test_serialise_requires_all_types() -> None:
    data = make_data()
    partial = replace(data, hazards={"FL": data.hazards["FL"]})
    with pytest.raises(ValueError, match="hazard types"):
        serialise(partial)


def test_load_options(tmp_path: Path) -> None:
    first = save_thinkhazard(make_data(), START, tmp_path, NOW).snapshot
    greece = save_thinkhazard(make_data(("97",)), START, tmp_path, NOW + SEC).snapshot
    assert load_thinkhazard(tmp_path).source_info["snapshot_id"] == first.id
    assert load_thinkhazard(tmp_path, countries=("97",)).source_info["snapshot_id"] == greece.id
    by_id = load_thinkhazard(tmp_path, snapshot_id=greece.id)
    assert by_id.source_info["countries"] == ["97"]
    subset = load_thinkhazard(tmp_path, hazard_types=("EQ", "FL"))
    assert list(subset.hazards) == ["EQ", "FL"]
    assert subset.source_info["hazard_types"] == ["EQ", "FL"]


def test_load_errors(tmp_path: Path) -> None:
    with pytest.raises(SnapshotError, match="fetch"):
        load_thinkhazard(tmp_path)
    snapshot = save_thinkhazard(make_data(), START, tmp_path, NOW).snapshot
    with pytest.raises(SnapshotError):
        load_thinkhazard(tmp_path, snapshot_id="nope")
    with pytest.raises(SnapshotError, match="fetch"):
        load_thinkhazard(tmp_path, countries=("97",))
    with pytest.raises(ValueError):
        load_thinkhazard(tmp_path, hazard_types=("XX",))
    file = snapshot.path / "hazard_level_FL.csv"
    file.write_bytes(file.read_bytes().replace(b"LOW", b"HIG"))
    with pytest.raises(SnapshotError, match="modified"):
        load_thinkhazard(tmp_path)


def test_identical_resave_and_changes(tmp_path: Path) -> None:
    data = make_data()
    assert save_thinkhazard(data, START, tmp_path).created
    # loaded data, saved again: no new directory
    again = save_thinkhazard(load_thinkhazard(tmp_path), START, tmp_path)
    assert not again.created
    # rounding noise is not a change
    noisy = set_geometry(data.boundaries, 0, poly(0.1234567891 + 1e-9))
    assert not save_thinkhazard(replace(data, boundaries=noisy), START, tmp_path).created


def report(old: ThinkHazardData, new: ThinkHazardData) -> dict[str, Any]:
    return compare(serialise(old), serialise(new))


def only(changes: dict[str, Any], key: str) -> None:
    for other in ("added", "removed", "renamed", "level_changes", "boundaries_changed"):
        assert bool(changes[other]) == (other == key), other


def test_change_level() -> None:
    changes = report(make_data(), edit_levels(make_data(), "FL", 0, "HIG"))
    only(changes, "level_changes")
    assert changes["level_changes"][0] == {
        "country_code": "5",
        "division_code": "0",
        "division_name": "Zero",
        "hazard_type": "FL",
        "old": "LOW",
        "new": "HIG",
    }


def test_change_rename() -> None:
    data = make_data()
    hazards = {h: t.assign(division_name=["Nul", "Ünï Çode", "NA"]) for h, t in data.hazards.items()}
    boundaries = data.boundaries.assign(division_name=["Nul", "Ünï Çode", "NA"])
    changes = report(data, replace(data, hazards=hazards, boundaries=boundaries))
    only(changes, "renamed")
    assert changes["renamed"][0]["old"] == {"division_name": "Zero"}
    assert changes["renamed"][0]["new"] == {"division_name": "Nul"}


def test_change_boundary_including_null() -> None:
    data = make_data()
    only(report(data, edit_boundaries(data, 0, poly(5))), "boundaries_changed")
    to_null = report(data, edit_boundaries(data, 0, None))
    only(to_null, "boundaries_changed")
    from_null = report(data, edit_boundaries(data, 1, poly(3)))
    only(from_null, "boundaries_changed")


def test_change_added_removed() -> None:
    data = make_data()
    keep = [0, 1]
    smaller = ThinkHazardData(
        {h: t.iloc[keep] for h, t in data.hazards.items()},
        data.boundaries.iloc[keep],
        data.source_info,
    )
    removed = report(data, smaller)
    only(removed, "removed")
    assert removed["removed"][0]["division_code"] == "2"
    added = report(smaller, data)
    only(added, "added")


def test_summary_counts(tmp_path: Path) -> None:
    data = make_data()
    save_thinkhazard(data, START, tmp_path, NOW)
    changed = edit_levels(edit_levels(data, "FL", 0, "HIG"), "EQ", 1, "LOW")
    result = save_thinkhazard(changed, START, tmp_path, NOW + SEC)
    assert result.created and result.changes is not None
    text = summarise(result.changes)
    assert "level changes:       2" in text and "EQ: 1" in text and "FL: 1" in text
    saved = json.loads((result.snapshot.path / "changes.json").read_text())
    assert saved == result.changes
    assert copy.deepcopy(saved)["previous"] in text
