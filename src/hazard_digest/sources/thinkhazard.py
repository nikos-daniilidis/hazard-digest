"""Download ThinkHazard! ADM1 hazard levels and boundaries.

See docs/specifications/stage-a-data-download.md.
"""

import logging
import re
import threading
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

import geopandas
import pandas
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from hazard_digest.config import HAZARD_TYPES, Config
from hazard_digest.vocabulary import LEVELS as _LEVELS
from hazard_digest.vocabulary import no_data
from hazard_digest.http import Client, FetchError, HttpClient
from hazard_digest.sources.partial import PartialRecord

logger = logging.getLogger(__name__)

DEFAULT_PARTIAL_DIR = Path("data/partial/thinkhazard")
LEVELS = (*_LEVELS, no_data()[0])

_SOURCE_CRS = "EPSG:3857"
_TARGET_CRS = "EPSG:4326"
_DIVISION_COLUMNS = ["division_code", "division_name", "country_code", "country_name"]
_SITEMAP_ENTRY = re.compile(r"/report/(\d+)-([^<\"?#/\s]+)\s*</loc>")

_T = TypeVar("_T")
_Feature = tuple[str, str, BaseGeometry | None]  # code, name, geometry


class ParseError(ValueError):
    """A response does not have the expected shape."""


@dataclass(frozen=True)
class Division:
    """One ADM1 region.

    Attributes:
        code: Division code.
        name: Division name.
        country_code: Code of the country it belongs to.
        country_name: Name of that country.
        geometry: Boundary in EPSG:3857, or None if the source has none.
    """

    code: str
    name: str
    country_code: str
    country_name: str
    geometry: BaseGeometry | None


@dataclass(frozen=True)
class ThinkHazardData:
    """A complete download.

    Attributes:
        hazards: One table of levels per configured hazard type.
        boundaries: Division boundaries in EPSG:4326.
        source_info: Where the data came from, without a timestamp.
    """

    hazards: dict[str, pandas.DataFrame]
    boundaries: geopandas.GeoDataFrame
    source_info: dict[str, Any]


@dataclass(frozen=True)
class FetchResult:
    """The outcome of a download.

    Attributes:
        data: The downloaded data, or None while anything is missing.
        missing_countries: Countries not fetched; their regions are unknown.
        missing_divisions: Divisions lacking geometry or levels.
        record: Stored responses. Call `record.clear()` once the data is saved.
    """

    data: ThinkHazardData | None
    missing_countries: list[str]
    missing_divisions: list[str]
    record: PartialRecord

    @property
    def complete(self) -> bool:
        return not self.missing_countries and not self.missing_divisions


# Parsing (no network access)


def parse_country_codes(sitemap_xml: str, extra: Iterable[str] = ()) -> list[str]:
    """Find the countries among the sitemap entries.

    An entry is a country when no other entry's slug is a hyphen-delimited
    prefix of its own.

    Args:
        sitemap_xml: The sitemap document.
        extra: Countries this rule misses. Those not in the sitemap are
            skipped with a warning.

    Returns:
        Sorted country codes, empty if the rule finds none.
    """
    entries = dict(_SITEMAP_ENTRY.findall(sitemap_xml))
    slugs = set(entries.values())

    def has_parent(slug: str) -> bool:
        parts = slug.split("-")
        return any("-".join(parts[:end]) in slugs for end in range(1, len(parts)))

    codes = {code for code, slug in entries.items() if not has_parent(slug)}
    if not codes:
        return []
    for code in extra:
        if code in entries:
            codes.add(code)
        else:
            logger.warning("Extra country code %s is not in the sitemap", code)
    return sorted(codes)


def parse_divisions(geojson: Any, country_code: str) -> list[Division]:
    """Extract the ADM1 divisions from a country geojson response.

    Args:
        geojson: Response holding the country and its direct children.
        country_code: Code of the country that was requested.

    Returns:
        The children, without the country itself.

    Raises:
        ParseError: The format is unexpected or the country is not in it.
    """
    features = _parse_features(geojson)
    country_name = _find_feature(features, country_code)[1]
    return [
        Division(code, name, country_code, country_name, geometry)
        for code, name, geometry in features
        if code != country_code
    ]


def parse_levels(report: Any, code: str) -> dict[str, str]:
    """Extract the hazard levels from a division report.

    Args:
        report: Response of the report route.
        code: Division code, used in error messages.

    Returns:
        Level by hazard type, for all 11 types whatever the configuration.

    Raises:
        ParseError: The format is unexpected, a type is missing or a level is
            unknown.
    """
    try:
        levels = {
            item["hazardtype"]["mnemonic"]: item["hazardlevel"]["mnemonic"]
            for item in report
        }
    except (KeyError, TypeError) as error:
        raise ParseError(f"Division {code}: unexpected report format") from error

    missing = [hazard for hazard in HAZARD_TYPES if hazard not in levels]
    if missing:
        raise ParseError(f"Division {code}: no level for {', '.join(missing)}")
    unknown = sorted(
        {str(levels[h]) for h in HAZARD_TYPES if levels[h] not in LEVELS}
    )
    if unknown:
        raise ParseError(f"Division {code}: unknown level {', '.join(unknown)}")
    return {hazard: levels[hazard] for hazard in HAZARD_TYPES}


def _parse_features(geojson: Any) -> list[_Feature]:
    """Read code, name and geometry from each geojson feature."""
    try:
        features = []
        for feature in geojson["features"]:
            code = str(feature["properties"]["code"])
            name = feature["properties"]["name"]
            if not code.isdigit():
                raise ParseError(f"Invalid division code: {code!r}")
            geometry = feature["geometry"]
            features.append((code, name, shape(geometry) if geometry else None))
    except ParseError:
        raise
    except Exception as error:  # shapely raises several types on bad geometry
        raise ParseError("Unexpected geojson format") from error
    return features


def _find_feature(features: list[_Feature], code: str) -> _Feature:
    """Return the feature with this code, or raise ParseError."""
    for feature in features:
        if feature[0] == code:
            return feature
    raise ParseError(f"Division {code} is not in its own geojson response")


# Fetching


class _Fetcher:
    """Requests with a response cache and a circuit breaker.

    Args:
        client: Makes the requests.
        config: Supplies the base URL and the failure limit.
        record: Where responses are cached; None disables caching.
    """

    def __init__(
        self, client: Client, config: Config, record: PartialRecord | None = None
    ) -> None:
        self.client = client
        self.base_url = config.base_url
        self.record = record
        self._max_failures = config.max_consecutive_failures
        self._failures = 0
        self._lock = threading.Lock()

    def get(self, kind: str, code: str, parse: Callable[[Any], _T]) -> _T:
        """Return a parsed response, using the stored copy if there is one.

        Only responses that parse are stored. A request or parse failure counts
        toward the breaker; once it opens, nothing more is requested, though
        stored responses are still served.

        Args:
            kind: One of "countries", "geometries" or "levels".
            code: Division code.
            parse: Turns the decoded JSON into the result.

        Returns:
            Whatever `parse` returns.

        Raises:
            FetchError: The request failed or the breaker is open.
            ParseError: The response has the wrong shape.
        """
        if self.record is not None:
            payload = self.record.load(kind, code)
            if payload is not None:
                return parse(payload)

        suffix = "json" if kind == "levels" else "geojson"
        url = f"{self.base_url}/en/report/{code}.{suffix}"
        with self._lock:
            if self._failures >= self._max_failures:
                raise FetchError(f"{url}: not requested, too many failures in a row")
        try:
            payload = self.client.get_json(url)
            result = parse(payload)
        except (FetchError, ParseError) as error:
            logger.warning("Request failed: %s", error)
            self._count_failure()
            raise
        with self._lock:
            # Once open, the breaker stays open for the rest of the run
            if self._failures < self._max_failures:
                self._failures = 0
        if self.record is not None:
            self.record.save(kind, code, payload)
        return result

    def _count_failure(self) -> None:
        """Record a failure, logging when it opens the breaker."""
        with self._lock:
            self._failures += 1
            if self._failures == self._max_failures:
                logger.error(
                    "%d requests in a row failed; sending no more requests",
                    self._failures,
                )


def list_country_codes(client: Client, config: Config) -> list[str]:
    """List the countries to download, using the sitemap.

    Args:
        client: Makes the request.
        config: Supplies the base URL, extra codes and wanted countries.

    Returns:
        Every country code, or `config.countries` if set, sorted.

    Raises:
        FetchError: The sitemap request failed or lists no countries.
        ValueError: A configured code is not a country.
    """
    sitemap = client.get_text(f"{config.base_url}/sitemap.xml")
    codes = parse_country_codes(sitemap, config.extra_country_codes)
    if not codes:
        raise FetchError("No countries found in the sitemap")
    logger.info("The sitemap lists %d countries", len(codes))
    if not config.countries:
        return codes
    unknown = sorted(set(config.countries) - set(codes))
    if unknown:
        raise ValueError(f"Not country codes: {', '.join(unknown)}")
    return sorted(set(config.countries))


def fetch_country_divisions(
    client: Client, code: str, config: Config | None = None
) -> list[Division]:
    """Fetch one country's ADM1 divisions, filling in null geometries.

    Args:
        client: Makes the requests.
        code: Country code.
        config: Supplies the base URL; defaults apply if None.

    Returns:
        The divisions. A geometry is None only if the source has none.

    Raises:
        FetchError: A request failed.
        ParseError: The country response has the wrong shape.
    """
    fetcher = _Fetcher(client, config or Config())
    divisions, failed = _country_divisions(fetcher, code)
    if failed:
        raise FetchError(f"No geometry for divisions {', '.join(failed)}")
    return divisions


def fetch_division_levels(
    client: Client, code: str, config: Config | None = None
) -> dict[str, str]:
    """Fetch one division's hazard levels.

    Args:
        client: Makes the request.
        code: Division code.
        config: Supplies the base URL; defaults apply if None.

    Returns:
        Level by hazard type.

    Raises:
        FetchError: The request failed.
        ParseError: The response has the wrong shape.
    """
    return _division_levels(_Fetcher(client, config or Config()), code)


def _division_levels(fetcher: _Fetcher, code: str) -> dict[str, str]:
    return fetcher.get("levels", code, lambda payload: parse_levels(payload, code))


def _country_divisions(
    fetcher: _Fetcher, code: str
) -> tuple[list[Division], list[str]]:
    """Fetch a country's divisions, requesting null geometries one at a time.

    A failed geometry request does not lose the country: the division is kept
    without geometry and its code reported.

    Args:
        fetcher: Makes the cached requests.
        code: Country code.

    Returns:
        The divisions, and the codes whose geometry request failed.

    Raises:
        FetchError: The country request failed.
        ParseError: The country response has the wrong shape.
    """
    divisions = fetcher.get(
        "countries", code, lambda payload: parse_divisions(payload, code)
    )
    if not divisions:
        logger.info("Country %s has no ADM1 divisions; skipping it", code)

    filled, failed = [], []
    for division in divisions:
        if division.geometry is None:
            try:
                geometry = fetcher.get(
                    "geometries",
                    division.code,
                    lambda payload: _find_feature(
                        _parse_features(payload), division.code
                    )[2],
                )
            except (FetchError, ParseError):
                failed.append(division.code)
            else:
                if geometry is None:
                    logger.warning(
                        "Division %s (%s) has no geometry", division.code, division.name
                    )
                division = replace(division, geometry=geometry)
        filled.append(division)
    return filled, failed


@contextmanager
def _thread_pool(workers: int) -> Iterator[ThreadPoolExecutor]:
    """A pool that drops queued work when interrupted, instead of running it."""
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        yield pool
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _try_fetch(function: Callable[..., _T], *args: object) -> _T | None:
    """Run a fetch, returning None if it failed (already logged)."""
    try:
        return function(*args)
    except (FetchError, ParseError):
        return None


def fetch_thinkhazard(
    config: Config,
    client: Client | None = None,
    update: bool = False,
    partial_dir: str | Path = DEFAULT_PARTIAL_DIR,
) -> FetchResult:
    """Download all ADM1 levels and boundaries.

    Args:
        config: What to download and how.
        client: Makes the requests; defaults to an `HttpClient`.
        update: Request only what an earlier run did not store. Without it,
            any earlier partial record is discarded.
        partial_dir: Directory of the partial download record.

    Returns:
        The data if everything was fetched, otherwise what is missing.

    Raises:
        FetchError: The sitemap request failed, or a complete download has no
            divisions or only no-data levels.
        ValueError: A configured code is not a country, or the configuration
            changed since the download being updated.
    """
    client = client or HttpClient(config)
    record, country_codes = _open_record(config, client, update, partial_dir)
    fetcher = _Fetcher(client, config, record)

    countries: dict[str, list[Division]] = {}  # by country code
    missing_countries: list[str] = []
    missing_divisions: set[str] = set()
    levels: dict[str, dict[str, str]] = {}  # by division code, then hazard type

    with _thread_pool(config.max_workers) as pool:
        country_results = pool.map(
            lambda code: _try_fetch(_country_divisions, fetcher, code), country_codes
        )
        for number, (code, result) in enumerate(zip(country_codes, country_results), 1):
            if result is None:
                missing_countries.append(code)
                continue
            countries[code], failed = result
            missing_divisions.update(failed)
            logger.info(
                "Country %d/%d (%s): %d divisions",
                number,
                len(country_codes),
                code,
                len(countries[code]),
            )

        for number, (code, divisions) in enumerate(countries.items(), 1):
            codes = [division.code for division in divisions]
            level_results = pool.map(
                lambda c: _try_fetch(_division_levels, fetcher, c), codes
            )
            for division_code, division_levels in zip(codes, level_results):
                if division_levels is None:
                    missing_divisions.add(division_code)
                else:
                    levels[division_code] = division_levels
            logger.info(
                "Levels %d/%d (country %s): done", number, len(countries), code
            )

    if missing_countries or missing_divisions:
        logger.warning(
            "Download incomplete: %d countries and %d divisions are missing. "
            "Run again with update=True to fetch them.",
            len(missing_countries),
            len(missing_divisions),
        )
        return FetchResult(
            None, missing_countries, sorted(missing_divisions), record
        )

    divisions = [d for group in countries.values() for d in group]
    geometry_requests = len(list((record.path / "geometries").glob("*.geojson")))
    data = _build_data(
        config,
        divisions,
        levels,
        country_count=len(countries),
        request_count=len(countries) + geometry_requests + len(levels),
    )
    return FetchResult(data, [], [], record)


def _open_record(
    config: Config, client: Client, update: bool, partial_dir: str | Path
) -> tuple[PartialRecord, list[str]]:
    """Resume or start the partial record, returning it with its countries."""
    if update:
        record = PartialRecord.resume(partial_dir, config)
        if record is not None:
            age = datetime.now(timezone.utc) - record.started_at
            logger.info(
                "Resuming a download started %.1f hours ago",
                age.total_seconds() / 3600,
            )
            return record, record.country_codes
        logger.info("No partial download to update; starting a new one")

    # List first: a failure here must leave any earlier record in place
    country_codes = list_country_codes(client, config)
    return PartialRecord.start(partial_dir, config, country_codes), country_codes


def _build_data(
    config: Config,
    divisions: list[Division],
    levels: dict[str, dict[str, str]],
    country_count: int,
    request_count: int,
) -> ThinkHazardData:
    """Assemble the sorted tables, raising FetchError if they look empty."""
    if not divisions:
        raise FetchError("The download contains no divisions")
    if all(level == "no-data" for d in levels.values() for level in d.values()):
        raise FetchError("Every hazard level is no-data")

    divisions = sorted(divisions, key=lambda d: (d.code, d.country_code))
    if len({d.code for d in divisions}) < len(divisions):
        logger.warning("Some division codes appear under more than one country")

    table = pandas.DataFrame(
        [(d.code, d.name, d.country_code, d.country_name) for d in divisions],
        columns=_DIVISION_COLUMNS,
    )
    hazards = {
        hazard: table.assign(hazard_level=[levels[d.code][hazard] for d in divisions])
        for hazard in config.hazard_types
    }
    boundaries = geopandas.GeoDataFrame(
        table.copy(),
        # the stubs disallow None, but divisions without geometry are kept
        geometry=[d.geometry for d in divisions],  # type: ignore[arg-type]
        crs=_SOURCE_CRS,
    ).to_crs(_TARGET_CRS)

    source_info = {
        "base_url": config.base_url,
        "hazard_types": list(config.hazard_types),
        "countries": sorted(config.countries),
        "extra_country_codes": sorted(config.extra_country_codes),
        "country_count": country_count,
        "request_count": request_count,
    }
    return ThinkHazardData(hazards, boundaries, source_info)
