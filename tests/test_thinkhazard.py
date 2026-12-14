import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas
import pytest
from conftest import FIXTURES, FakeClient, collection, feature, load_fixture

from hazard_digest.config import HAZARD_TYPES, Config, load_config
from hazard_digest.http import FetchError
from hazard_digest.sources.thinkhazard import (
    FetchResult,
    ParseError,
    ThinkHazardData,
    fetch_country_divisions,
    fetch_thinkhazard,
    parse_country_codes,
    parse_divisions,
    parse_levels,
)


def fetch(
    config: Config, client: FakeClient, tmp_path: Path, **kwargs: Any
) -> FetchResult:
    return fetch_thinkhazard(config, client, partial_dir=tmp_path / "rec", **kwargs)


def data_of(result: FetchResult) -> ThinkHazardData:
    assert result.data is not None
    return result.data


def assert_same_data(a: ThinkHazardData, b: ThinkHazardData) -> None:
    for hazard in a.hazards:
        pandas.testing.assert_frame_equal(a.hazards[hazard], b.hazards[hazard])
    pandas.testing.assert_frame_equal(a.boundaries, b.boundaries)
    assert a.source_info == b.source_info


def no_data(report: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**item, "hazardlevel": {"mnemonic": "no-data"}} for item in report]


def test_country_rule() -> None:
    sitemap = (FIXTURES / "sitemap.xml").read_text()
    # Guinea-Bissau looks like a division of Guinea, so it needs to be an extra
    without = parse_country_codes(sitemap)
    assert without == ["0", "106", "181", "182", "97"]
    assert parse_country_codes(sitemap, ["105", "97", "999"]) == sorted(
        without + ["105"]
    )


def test_parse_divisions() -> None:
    divisions = parse_divisions(load_fixture("97.geojson"), "97")
    assert [(d.code, d.name) for d in divisions] == [
        ("1337", "Attiki"),
        ("1343", "Kriti"),
    ]
    assert {(d.country_code, d.country_name) for d in divisions} == {("97", "Greece")}


def test_parse_divisions_code_zero() -> None:
    geojson = collection(feature("0", "Base Areas"))
    assert parse_divisions(geojson, "0") == []


@pytest.mark.parametrize(
    "geojson", [{}, collection(feature("5", "Other")), {"features": [{}]}]
)
def test_parse_divisions_rejects(geojson: dict[str, Any]) -> None:
    with pytest.raises(ParseError):
        parse_divisions(geojson, "97")


def test_parse_levels() -> None:
    report = load_fixture("report.json")
    assert tuple(parse_levels(report, "1")) == HAZARD_TYPES
    assert set(parse_levels(no_data(report), "1").values()) == {"no-data"}


def test_parse_levels_rejects() -> None:
    report = load_fixture("report.json")
    with pytest.raises(ParseError, match="no level for"):
        parse_levels(report[1:], "1")
    report[0]["hazardlevel"]["mnemonic"] = "HUGE"
    with pytest.raises(ParseError, match="unknown level HUGE"):
        parse_levels(report, "1")


def test_null_geometry_filled(client: FakeClient) -> None:
    client.responses["en/report/105.geojson"] = collection(
        feature("105", "Guinea-Bissau"), feature("1391", "Quinara", geometry=False)
    )
    client.responses["en/report/1391.geojson"] = collection(feature("1391", "Quinara"))
    [division] = fetch_country_divisions(client, "105")
    assert division.geometry is not None


def test_null_geometry_kept_with_warning(
    client: FakeClient, config: Config, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    null = collection(
        feature("105", "Guinea-Bissau"), feature("1391", "Quinara", geometry=False)
    )
    client.responses["en/report/105.geojson"] = null
    client.responses["en/report/1391.geojson"] = collection(
        feature("1391", "Quinara", geometry=False)
    )
    result = fetch(config, client, tmp_path)
    assert result.complete
    assert data_of(result).boundaries.geometry.isna().sum() == 1
    assert "has no geometry" in caplog.text
    assert data_of(result).source_info["request_count"] == 6 + 1 + 3


def test_end_to_end(client: FakeClient, config: Config, tmp_path: Path) -> None:
    result = fetch(config, client, tmp_path)
    assert result.complete
    data = data_of(result)

    assert list(data.hazards) == list(HAZARD_TYPES)
    assert list(data.hazards["FL"].columns) == [
        "division_code",
        "division_name",
        "country_code",
        "country_name",
        "hazard_level",
    ]
    assert list(data.hazards["FL"].division_code) == ["1337", "1343", "1391"]
    assert list(data.boundaries.columns) == [
        "division_code",
        "division_name",
        "country_code",
        "country_name",
        "geometry",
    ]
    assert data.boundaries.crs is not None
    assert data.boundaries.crs.to_epsg() == 4326
    assert 19 < data.boundaries.total_bounds[2] < 30  # degrees, not metres
    assert data.source_info["country_count"] == 6
    assert result.record.path.exists()  # kept until stage B clears it

    client.responses["en/report/97.geojson"]["features"].reverse()
    assert_same_data(data, data_of(fetch(config, client, tmp_path)))


def test_hazard_types_filter_output(client: FakeClient, tmp_path: Path) -> None:
    result = fetch(Config(hazard_types=("EQ",)), client, tmp_path)
    assert list(data_of(result).hazards) == ["EQ"]


def test_partial_failure_then_update(
    client: FakeClient, config: Config, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clean = data_of(
        fetch_thinkhazard(config, client, partial_dir=tmp_path / "clean")
    )
    client.failing = {"en/report/97.geojson", "en/report/1391.json"}
    result = fetch(config, client, tmp_path)
    assert result.data is None and not result.complete
    assert result.missing_countries == ["97"]
    assert result.missing_divisions == ["1391"]
    assert "Download incomplete" in caplog.text

    client.failing = set()
    client.requested.clear()
    updated = fetch(config, client, tmp_path, update=True)
    assert sorted(client.requested) == [
        "en/report/1337.json",
        "en/report/1343.json",
        "en/report/1391.json",
        "en/report/97.geojson",
    ]
    assert_same_data(data_of(updated), clean)


def test_unparseable_response_is_not_stored(
    client: FakeClient, config: Config, tmp_path: Path
) -> None:
    client.responses["en/report/1391.json"] = []
    result = fetch(config, client, tmp_path)
    assert result.missing_divisions == ["1391"]
    assert result.record.load("levels", "1391") is None


def test_update_guards(
    client: FakeClient, config: Config, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    assert fetch(config, client, tmp_path, update=True).complete
    assert "starting a new one" in caplog.text

    assert fetch(
        replace(config, hazard_types=("FL",)), client, tmp_path, update=True
    ).complete
    with pytest.raises(ValueError, match="countries"):
        fetch(replace(config, countries=("97",)), client, tmp_path, update=True)


def test_fresh_run_discards_record(
    client: FakeClient, config: Config, tmp_path: Path
) -> None:
    fetch(config, client, tmp_path)
    client.requested.clear()
    fetch(config, client, tmp_path)
    assert "en/report/1337.json" in client.requested


@pytest.mark.parametrize("countries", [("97", "1337"), ("999999999",)])
def test_configured_code_must_be_a_country(
    client: FakeClient, config: Config, tmp_path: Path, countries: tuple[str, ...]
) -> None:
    record = fetch(config, client, tmp_path).record
    client.requested.clear()
    with pytest.raises(ValueError, match="Not country codes"):
        fetch(replace(config, countries=countries), client, tmp_path)
    assert client.requested == ["sitemap.xml"]
    assert record.load("levels", "1337") is not None


def test_configured_countries(
    client: FakeClient, config: Config, tmp_path: Path
) -> None:
    result = fetch(replace(config, countries=("97",)), client, tmp_path)
    assert list(data_of(result).boundaries.division_code) == ["1337", "1343"]
    assert "en/report/105.geojson" not in client.requested


def test_circuit_breaker(client: FakeClient, tmp_path: Path) -> None:
    config = Config(max_workers=1, max_consecutive_failures=2)
    # Countries are requested in the order 0, 105, 106, 181, 182, 97
    client.failing = {"en/report/106.geojson", "en/report/181.geojson"}
    result = fetch(config, client, tmp_path)
    assert result.missing_countries == ["106", "181", "182", "97"]
    assert result.missing_divisions == ["1391"]  # its levels were never requested
    assert client.requested[-1] == "en/report/181.geojson"
    assert result.record.load("countries", "105") is not None


def test_sitemap_failure(client: FakeClient, config: Config, tmp_path: Path) -> None:
    client.failing = {"sitemap.xml"}
    with pytest.raises(FetchError):
        fetch(config, client, tmp_path)


def test_no_countries(client: FakeClient, config: Config, tmp_path: Path) -> None:
    client.responses["sitemap.xml"] = "<urlset></urlset>"
    with pytest.raises(FetchError, match="No countries"):
        fetch(config, client, tmp_path)


def test_no_divisions(client: FakeClient, config: Config, tmp_path: Path) -> None:
    with pytest.raises(FetchError, match="no divisions"):
        fetch(replace(config, countries=("0",)), client, tmp_path)


def test_all_no_data(client: FakeClient, config: Config, tmp_path: Path) -> None:
    for code in ("1337", "1343", "1391"):
        path = f"en/report/{code}.json"
        client.responses[path] = no_data(client.responses[path])
    with pytest.raises(FetchError, match="no-data"):
        fetch(config, client, tmp_path)


@pytest.mark.live
def test_live_greece(tmp_path: Path) -> None:
    config = replace(load_config(), countries=("97",))
    result = fetch_thinkhazard(config, partial_dir=tmp_path / "rec")
    assert result.complete
    assert len(data_of(result).boundaries) == 13
    assert len(data_of(result).hazards) == 11
    assert all(len(frame) == 13 for frame in data_of(result).hazards.values())
    assert data_of(result).boundaries.geometry.notna().all()
