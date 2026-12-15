import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import geopandas
import pandas
import pytest
import shapely
from shapely.geometry import MultiPolygon, Polygon, box

from hazard_digest.processing import (
    LEVELS,
    add_area,
    join_hazard,
    order_levels,
    process_thinkhazard,
    repair_geometry,
    split_antimeridian,
    split_geometry,
)
from hazard_digest.sources.thinkhazard import ThinkHazardData
from hazard_digest.sources.thinkhazard_snapshot import load_thinkhazard

BOWTIE = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])


def boundaries(
    geoms: Sequence[shapely.Geometry | None],
    codes: list[str] | None = None,
    country: list[str] | None = None,
    names: list[str] | None = None,
) -> geopandas.GeoDataFrame:
    n = len(geoms)
    codes = codes or [str(i) for i in range(n)]
    return geopandas.GeoDataFrame(
        {
            "division_code": codes,
            "division_name": [f"Name {c}" for c in codes],
            "country_code": country or ["1"] * n,
            "country_name": names or ["Land"] * n,
        },
        geometry=geopandas.GeoSeries(cast(Any, list(geoms)), crs="EPSG:4326"),
    )


def levels(codes: list[str], values: list[str], country: list[str] | None = None) -> pandas.DataFrame:
    return pandas.DataFrame(
        {
            "division_code": codes,
            "division_name": ["other name"] * len(codes),
            "country_code": country or ["1"] * len(codes),
            "country_name": ["Other"] * len(codes),
            "hazard_level": values,
        }
    )


def test_repair() -> None:
    good = box(5, 5, 6, 6)
    frame = boundaries([BOWTIE, good, None])
    before = frame.geometry.copy()
    fixed, count = repair_geometry(frame)
    assert count == 1
    assert fixed.geometry.is_valid[[0, 1]].all()
    assert fixed.geometry.iloc[1].equals(good)
    assert fixed.geometry.iloc[2] is None
    assert frame.geometry.equals(before)
    # a line-only repair result becomes null
    line_like = Polygon([(0, 0), (1, 1), (2, 2), (0, 0)])
    fixed2, count2 = repair_geometry(boundaries([line_like]))
    assert count2 == 1 and fixed2.geometry.iloc[0] is None


def test_repair_collection_keeps_polygons() -> None:
    # self-touching ring: make_valid yields polygon plus possibly lines
    shape = Polygon([(0, 0), (2, 0), (2, 2), (1, 0), (0, 2)])
    fixed, _ = repair_geometry(boundaries([shape]))
    assert fixed.geometry.iloc[0].geom_type in ("Polygon", "MultiPolygon")


def test_split() -> None:
    # a polygon already cut in two at +-180 (as the source provides it)
    both = MultiPolygon([box(170, 0, 180, 10), box(-180, 0, -170, 10)])
    frame = boundaries([both, box(0, 0, 10, 10)], ["a", "b"])
    out, split, exempt = split_antimeridian(frame)
    assert split == ["a"] and exempt == []
    geom = cast(MultiPolygon, out.geometry.iloc[0])
    assert geom.geom_type == "MultiPolygon"
    assert all(g.bounds[2] - g.bounds[0] <= 180 for g in geom.geoms)
    assert geom.area == pytest.approx(both.area)
    assert out.geometry.iloc[1].equals(frame.geometry.iloc[1])


def test_split_geometry_drops_slivers() -> None:
    result = cast(MultiPolygon, split_geometry(MultiPolygon([box(170, 0, 180, 10), box(-180, 0, -170, 10)])))
    assert all(isinstance(g, Polygon) for g in result.geoms)


def test_split_exempt() -> None:
    wide = box(-180, -90, 180, -60)
    out, split, exempt = split_antimeridian(boundaries([wide], ["9"], names=["Antarctica"]))
    assert split == [] and exempt == ["9"]
    assert out.geometry.iloc[0].equals(wide)


def test_join() -> None:
    b = boundaries([box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 0, 3, 1)], ["1", "2", "3"])
    lv = levels(["2", "3", "4"], ["LOW", "HIG", "VLO"])
    joined, no_level, no_boundary = join_hazard(b, lv)
    assert sorted(joined["division_code"]) == ["2", "3"]
    assert set(joined["division_name"]) == {"Name 2", "Name 3"}
    assert set(joined["country_name"]) == {"Land"}
    assert no_level == ["1"] and no_boundary == ["4"]


def test_join_key_across_countries() -> None:
    b = boundaries([box(0, 0, 1, 1), box(1, 0, 2, 1)], ["1", "1"], country=["10", "20"])
    lv = levels(["1", "1"], ["LOW", "HIG"], country=["10", "20"])
    joined, a, c = join_hazard(b, lv)
    assert a == [] and c == []
    assert dict(zip(joined["country_code"], joined["hazard_level"])) == {"10": "LOW", "20": "HIG"}


def data_for(b: geopandas.GeoDataFrame, lv: pandas.DataFrame) -> ThinkHazardData:
    return ThinkHazardData({"FL": lv}, b, {"snapshot_id": "x"})


def test_duplicate_key_raises() -> None:
    b = boundaries([box(0, 0, 1, 1), box(1, 0, 2, 1)], ["1", "1"])
    with pytest.raises(ValueError, match="duplicated"):
        process_thinkhazard(data_for(b, levels(["1"], ["LOW"])))
    b2 = boundaries([box(0, 0, 1, 1)], ["1"])
    with pytest.raises(ValueError, match="duplicated"):
        process_thinkhazard(data_for(b2, levels(["1", "1"], ["LOW", "LOW"])))


def test_levels_and_order() -> None:
    b = add_area(boundaries([box(0, 0, 1, 1)] * 3, ["a", "b", "c"]))
    frame = order_levels(join_hazard(b, levels(["a", "b", "c"], ["HIG", "no-data", "VLO"]))[0])
    level = frame["level"]
    assert list(level.cat.categories) == list(LEVELS) and level.cat.ordered
    assert level.isna().sum() == 1
    assert level.max() == "HIG" and level.min() == "VLO"
    with pytest.raises(ValueError, match="'XXX'.*'a'"):
        order_levels(join_hazard(b, levels(["a"], ["XXX"]))[0])


def test_draw_order() -> None:
    geoms = [box(0, 0, 4, 4), box(0, 0, 1, 1), box(10, 0, 11, 1), box(20, 0, 21, 1), box(0, 0, 2, 2)]
    b = add_area(boundaries(geoms, ["big", "small", "tie_b", "tie_a", "mid"]))
    lv = levels(["big", "small", "tie_b", "tie_a", "mid"], ["LOW", "HIG", "LOW", "LOW", "no-data"])
    frame = order_levels(join_hazard(b, lv)[0])
    codes = list(frame["division_code"])
    assert codes[0] == "mid"  # no-data first despite not being largest
    assert codes[1] == "big"
    assert codes[2:] == ["tie_a", "tie_b", "small"]
    assert list(frame["draw_order"]) == list(range(5))
    # overlapping: smaller data-bearing region is drawn after the large one
    assert codes.index("small") > codes.index("big")


def test_draw_order_tie_by_code() -> None:
    b = add_area(boundaries([box(0, 0, 1, 1), box(5, 0, 6, 1)], ["b", "a"]))
    frame = order_levels(join_hazard(b, levels(["a", "b"], ["LOW", "LOW"]))[0])
    assert list(frame["division_code"]) == ["a", "b"]


def test_area_latitude() -> None:
    b = add_area(boundaries([box(0, 0, 1, 1), box(0, 70, 1, 71)]))
    assert b["area"].iloc[0] > 2 * b["area"].iloc[1]


def test_null_geometry_area_zero() -> None:
    b = add_area(boundaries([None, box(0, 0, 1, 1)]))
    assert b["area"].iloc[0] == 0


def test_wrong_crs_raises() -> None:
    b = boundaries([box(0, 0, 1, 1)], ["1"]).to_crs("EPSG:3857")
    with pytest.raises(ValueError, match="EPSG:4326"):
        process_thinkhazard(data_for(b, levels(["1"], ["LOW"])))


def test_input_unchanged_and_report(caplog: pytest.LogCaptureFixture) -> None:
    b = boundaries([BOWTIE, box(5, 5, 6, 6), MultiPolygon([box(170, 0, 180, 1), box(-180, 0, -170, 1)])], ["1", "2", "3"])
    snapshot = b.copy()
    lv = levels(["2", "3", "7"], ["LOW", "no-data", "HIG"])
    with caplog.at_level(logging.WARNING):
        out = process_thinkhazard(data_for(b, lv))
    assert b.geometry.equals(snapshot.geometry) and list(b.columns) == list(snapshot.columns)
    r = out.report
    assert r.repaired_geometries == 1
    assert r.antimeridian_split == ("3",)
    assert r.dropped_boundaries == {"FL": ("1",)}
    assert r.dropped_levels == {"FL": ("7",)}
    text = caplog.text
    assert "FL" in text and "'1'" in text and "'7'" in text and "repaired 1" in text
    assert out.source_info == {"snapshot_id": "x"}


SNAPSHOTS = Path(__file__).parent.parent / "data" / "thinkhazard"


@pytest.mark.skipif(
    not SNAPSHOTS.is_dir() or not any(SNAPSHOTS.iterdir()), reason="no stored snapshot"
)
def test_real_snapshot() -> None:
    out = process_thinkhazard(load_thinkhazard())
    assert len(out.hazards) == 11
    assert out.report.repaired_geometries == 284
    assert len(out.report.antimeridian_split) == 5
    assert len(out.report.antimeridian_exempt) == 1
    assert not out.report.dropped_boundaries and not out.report.dropped_levels
    for frame in out.hazards.values():
        assert len(frame) == 3442
        assert frame.geometry.notna().all()
        assert list(frame["draw_order"]) == list(range(3442))
