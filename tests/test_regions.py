import hashlib
import re
from importlib import resources
from pathlib import Path

import geopandas
import numpy
import pytest
from pyproj import Transformer

from hazard_digest import config, processing, vocabulary
from hazard_digest.regions import GLOBE_ID, Region, fit_view, get_region, list_regions
from hazard_digest.vocabulary import load_reference

REFERENCE = resources.files("hazard_digest.reference")
SNAPSHOTS = Path("data/thinkhazard")


def ar6_frame() -> geopandas.GeoDataFrame:
    with resources.as_file(REFERENCE.joinpath("ar6_regions.geojson")) as path:
        return geopandas.read_file(path)


def crs_parameters(region: Region, projection: str | None = None) -> dict[str, float]:
    return {k: v for k, v in fit_view(region, projection).crs.to_dict().items() if isinstance(v, int | float)}


def test_registry_contents() -> None:
    regions = list_regions()
    ids = [r.id for r in regions]
    assert ids[0] == GLOBE_ID
    assert [r.kind for r in regions].count("continent") == 7
    assert [r.kind for r in regions].count("ar6") == 46
    assert len(ids) == len(set(ids)) == 54
    ar6 = [i for i in ids if i.startswith("ar6:")]
    assert ar6 == sorted(ar6)
    assert all(r.attribution for r in regions if r.kind == "ar6")
    assert not any(r.attribution for r in regions if r.kind != "ar6")


def test_lookup_ignores_case() -> None:
    assert get_region("ar6:sah") is get_region("ar6:SAH")
    assert get_region("North-America").id == "north-america"


def test_unknown_region_suggests_matches() -> None:
    with pytest.raises(ValueError, match="africa") as error:
        get_region("afric")
    assert "Unknown region" in str(error.value)
    with pytest.raises(ValueError, match="Unknown region"):
        get_region("nowhere-at-all-xyz")


def test_ocean_region_is_rejected() -> None:
    with pytest.raises(ValueError, match="ocean regions have no ThinkHazard! data"):
        get_region("ar6:SOO")


def test_ar6_file() -> None:
    frame = ar6_frame()
    assert len(frame) == 58
    assert frame["Acronym"].is_unique
    assert frame["Type"].isin(["Land", "Land-Ocean"]).sum() == 46
    digest = hashlib.sha256(REFERENCE.joinpath("ar6_regions.geojson").read_bytes()).hexdigest()
    assert digest in REFERENCE.joinpath("NOTICE.md").read_text("utf-8")


def test_ar6_vocabulary_matches_geometry() -> None:
    entries = load_reference("ar6_regions.toml")["region"]
    frame = ar6_frame().set_index("Acronym")
    assert set(entries) == set(frame.index)
    assert {k: v["type"] for k, v in entries.items()} == frame["Type"].to_dict()
    assert all(v["name"].strip() for v in entries.values())


def test_hazard_vocabulary() -> None:
    document = load_reference("thinkhazard_hazards.toml")
    assert list(document["hazard"]) == ["FL", "UF", "CF", "EQ", "LS", "TS", "VA", "CY", "DG", "EH", "WF"]
    assert list(document["level"]) == ["VLO", "LOW", "MED", "HIG"]
    assert all(v["name"].strip() for k in ("hazard", "level") for v in document[k].values())
    assert config.HAZARD_TYPES == tuple(document["hazard"])
    assert processing.LEVELS == tuple(document["level"])
    assert vocabulary.no_data() == ("no-data", "No data")


@pytest.mark.skipif(not any(SNAPSHOTS.glob("*")), reason="no stored snapshot")
def test_stored_levels_are_in_vocabulary() -> None:
    import pandas

    allowed = {*processing.LEVELS, processing.NO_DATA}
    for file in sorted(SNAPSHOTS.glob("*/hazard_level_*.csv")):
        assert set(pandas.read_csv(file, dtype=str)["hazard_level"]) <= allowed, file


def test_continents() -> None:
    entries = load_reference("continents.toml")["continent"]
    assert list(entries) == [
        "north-america", "south-america", "africa", "europe", "asia", "oceania", "antarctica"
    ]
    for entry in entries.values():
        assert entry["name"].strip()
        assert entry["lon_min"] < entry["lon_max"]
        assert -90 <= entry["lat_min"] < entry["lat_max"] <= 90
        assert entry["lon_max"] - entry["lon_min"] <= 360
    assert entries["oceania"]["lon_max"] > 180


def test_midlatitude_region_is_centred() -> None:
    params = crs_parameters(get_region("africa"))
    assert params["lat_0"] == pytest.approx((-36 + 38) / 2)
    assert params["lon_0"] == pytest.approx((-26 + 64) / 2)


def test_oceania_is_centred_past_180() -> None:
    assert crs_parameters(get_region("oceania"))["lon_0"] == pytest.approx(150)


@pytest.mark.parametrize(
    ("region_id", "lat_0"),
    [("ar6:GIC", 90), ("antarctica", -90), ("ar6:RAR", 90), ("ar6:EAN", -90)],
)
def test_polar_rule(region_id: str, lat_0: float) -> None:
    assert crs_parameters(get_region(region_id))["lat_0"] == lat_0


@pytest.mark.parametrize("region_id", ["ar6:RAR", "ar6:EAN", "antarctica"])
def test_wide_regions_use_lon_0_zero(region_id: str) -> None:
    assert crs_parameters(get_region(region_id)).get("lon_0", 0) == 0


def test_explicit_projection_wins() -> None:
    view = fit_view(get_region("africa"), "EPSG:6933")
    assert view.crs.to_epsg() == 6933
    with pytest.raises(ValueError, match="Invalid projection"):
        fit_view(get_region("africa"), "not-a-crs")


@pytest.mark.parametrize("region_id", ["africa", "oceania", "antarctica", "ar6:SAH", "ar6:RAR"])
def test_extent_contains_the_view_with_padding(region_id: str) -> None:
    import shapely

    region = get_region(region_id)
    view = fit_view(region)
    xy = shapely.get_coordinates(shapely.segmentize(region.view.boundary, 0.5))
    x, y = Transformer.from_crs("EPSG:4326", view.crs, always_xy=True).transform(xy[:, 0], xy[:, 1])
    xmin, ymin, xmax, ymax = view.extent
    assert xmin < numpy.min(x) and xmax > numpy.max(x)
    assert ymin < numpy.min(y) and ymax > numpy.max(y)
    pad = (numpy.min(x) - xmin) / (numpy.max(x) - numpy.min(x))
    assert pad == pytest.approx(0.05, abs=1e-6)


def test_globe_extent_is_robinson() -> None:
    view = fit_view(get_region(GLOBE_ID))
    assert view.crs.to_dict()["proj"] == "robin"
    assert view.window is None
    transformer = Transformer.from_crs("EPSG:4326", view.crs, always_xy=True)
    half_width = transformer.transform(180, 0)[0]
    assert view.extent[2] == pytest.approx(half_width * 1.04, rel=1e-3)


def test_window_ends_at_the_seam() -> None:
    assert fit_view(get_region("oceania")).window == (-30.0, 330.0)
    assert fit_view(get_region("antarctica")).window == (-180.0, 180.0)


def test_attribution_names_the_licence() -> None:
    assert re.search(r"CC BY 4\.0", get_region("ar6:SAH").attribution or "")
