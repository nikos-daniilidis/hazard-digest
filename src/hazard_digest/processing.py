"""Stage C: turn a loaded ThinkHazard! snapshot into plot-ready frames.

Everything runs in memory on each call; nothing is saved.
"""

import logging
from dataclasses import dataclass
from typing import Any

import geopandas
import numpy
import pandas
import shapely
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

from hazard_digest.sources.thinkhazard import ThinkHazardData
from hazard_digest.vocabulary import LEVELS, no_data

logger = logging.getLogger(__name__)

NO_DATA = no_data()[0]
ANTIMERIDIAN_EXEMPT = "Antarctica"
MAX_SPAN = 180.0
AREA_CRS = "EPSG:6933"
KEY = ["country_code", "division_code"]
OUTPUT_COLUMNS = [
    "division_code",
    "division_name",
    "country_code",
    "country_name",
    "hazard_level",
    "level",
    "area",
    "draw_order",
    "geometry",
]


@dataclass(frozen=True)
class ProcessingReport:
    """What processing changed or dropped.

    Attributes:
        repaired_geometries: Invalid geometries passed through `make_valid`.
        antimeridian_split: Division codes split at the antimeridian.
        antimeridian_exempt: Division codes over the span limit but exempt.
        dropped_boundaries: Hazard type to codes with no level row. Only
            types with drops appear.
        dropped_levels: Hazard type to codes with no boundary. Only types
            with drops appear.
    """

    repaired_geometries: int
    antimeridian_split: tuple[str, ...]
    antimeridian_exempt: tuple[str, ...]
    dropped_boundaries: dict[str, tuple[str, ...]]
    dropped_levels: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class ProcessedData:
    """Plot-ready output: one frame per hazard type, sorted by `draw_order`."""

    hazards: dict[str, geopandas.GeoDataFrame]
    report: ProcessingReport
    source_info: dict[str, Any]


def _polygonal(geometry: BaseGeometry | None) -> BaseGeometry | None:
    """Keep only the polygonal parts of a geometry; None if there are none."""
    if geometry is None or geometry.is_empty:
        return None
    if isinstance(geometry, (Polygon, MultiPolygon)):
        return geometry
    parts: list[Polygon] = []
    for part in getattr(geometry, "geoms", []):
        kept = _polygonal(part)
        if isinstance(kept, Polygon):
            parts.append(kept)
        elif isinstance(kept, MultiPolygon):
            parts.extend(kept.geoms)
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else MultiPolygon(parts)


def _check_unique(frame: pandas.DataFrame, what: str) -> None:
    duplicated = frame.duplicated(subset=KEY, keep=False)
    if duplicated.any():
        codes = sorted(set(frame.loc[duplicated, "division_code"]))
        raise ValueError(f"{what}: duplicated key {KEY} for divisions {codes}")


def repair_geometry(
    boundaries: geopandas.GeoDataFrame,
) -> tuple[geopandas.GeoDataFrame, int]:
    """Repair invalid geometry on a copy.

    Null geometry stays null. Invalid geometry goes through `make_valid`;
    only polygonal parts of the result are kept, and a geometry with none
    becomes null.

    Returns:
        The repaired frame and the number of geometries that were invalid.
    """
    result = boundaries.copy()
    geometry = result.geometry
    invalid = geometry.notna() & ~geometry.is_valid
    count = int(invalid.sum())
    if count:
        values: list[Any] = list(geometry)
        for i in numpy.flatnonzero(invalid.to_numpy()):
            values[i] = _polygonal(shapely.make_valid(values[i]))
        result[geometry.name] = geopandas.GeoSeries(
            values, index=result.index, crs=boundaries.crs
        )
    return result, count


def _shift_negative(geometry: BaseGeometry) -> BaseGeometry:
    """Add 360 to every longitude below 0."""

    def shift(coords: numpy.ndarray) -> numpy.ndarray:
        out = coords.copy()
        out[out[:, 0] < 0, 0] += 360.0
        return out

    return shapely.transform(geometry, shift)


def split_geometry(geometry: BaseGeometry) -> BaseGeometry:
    """Split one geometry at the antimeridian.

    Longitudes below 0 are shifted by +360, the result is repaired and cut
    into a western (0 to 180) and an eastern (180 to 360) half, and the
    eastern half is shifted back. Only polygonal pieces are kept, so a cut
    along an edge cannot leave lines or points behind.
    """
    shifted = shapely.make_valid(_shift_negative(geometry))
    west = shifted.intersection(box(0, -90, 180, 90))
    east = shifted.intersection(box(180, -90, 360, 90))
    east = shapely.transform(east, lambda c: c - numpy.array([360.0, 0.0]))
    pieces: list[Polygon] = []
    for half in (west, east):
        kept = _polygonal(half)
        if isinstance(kept, Polygon):
            pieces.append(kept)
        elif isinstance(kept, MultiPolygon):
            pieces.extend(kept.geoms)
    return MultiPolygon(pieces)


def split_antimeridian(
    boundaries: geopandas.GeoDataFrame,
) -> tuple[geopandas.GeoDataFrame, list[str], list[str]]:
    """Split divisions whose longitude span exceeds 180 degrees.

    Divisions whose `country_name` is `ANTIMERIDIAN_EXEMPT` are left alone.

    Returns:
        The frame, the codes split, and the exempt codes over the span.
    """
    result = boundaries.copy()
    bounds = result.geometry.bounds
    wide = ((bounds["maxx"] - bounds["minx"]) > MAX_SPAN).to_numpy()
    exempt = (result["country_name"] == ANTIMERIDIAN_EXEMPT).to_numpy()
    to_split = wide & ~exempt
    split_codes: list[str] = []
    values: list[Any] = list(result.geometry)
    for i in numpy.flatnonzero(to_split):
        values[i] = split_geometry(values[i])
        split_codes.append(str(result["division_code"].iloc[i]))
    if split_codes:
        result[result.geometry.name] = geopandas.GeoSeries(
            values, index=result.index, crs=boundaries.crs
        )
    exempt_codes = [str(c) for c in result["division_code"][wide & exempt]]
    return result, split_codes, exempt_codes


def add_area(boundaries: geopandas.GeoDataFrame) -> geopandas.GeoDataFrame:
    """Add `area` in square metres, computed in EPSG:6933 on a temporary copy."""
    result = boundaries.copy()
    result["area"] = result.geometry.to_crs(AREA_CRS).area.fillna(0.0)
    return result


def join_hazard(
    boundaries: geopandas.GeoDataFrame, levels: pandas.DataFrame
) -> tuple[geopandas.GeoDataFrame, list[str], list[str]]:
    """Inner-join levels to boundaries on `(country_code, division_code)`.

    Names and codes come from the boundaries.

    Returns:
        The joined frame, the boundary codes with no level row, and the
        level codes with no boundary.
    """
    keys = levels[KEY + ["hazard_level"]]
    merged = boundaries.merge(keys, on=KEY, how="outer", indicator=True)
    only_boundary = merged["_merge"] == "left_only"
    only_level = merged["_merge"] == "right_only"
    dropped_boundaries = sorted(str(c) for c in merged.loc[only_boundary, "division_code"])
    dropped_levels = sorted(str(c) for c in merged.loc[only_level, "division_code"])
    joined = merged.loc[merged["_merge"] == "both"].drop(columns="_merge")
    joined = geopandas.GeoDataFrame(
        joined, geometry=boundaries.geometry.name, crs=boundaries.crs
    )
    return joined.reset_index(drop=True), dropped_boundaries, dropped_levels


def order_levels(frame: geopandas.GeoDataFrame) -> geopandas.GeoDataFrame:
    """Add `level` and `draw_order`, and return the frame sorted by the latter.

    `level` is an ordered categorical; `no-data` becomes missing. Draw order
    is: missing level first, then larger area first, then `division_code`
    as a string. Rows drawn later are drawn on top.
    """
    levels = frame["hazard_level"]
    unknown = ~levels.isin([*LEVELS, NO_DATA])
    if unknown.any():
        row = frame.loc[unknown].iloc[0]
        raise ValueError(
            f"unknown hazard level {row['hazard_level']!r} "
            f"for division {row['division_code']!r}"
        )
    result = frame.copy()
    result["level"] = pandas.Categorical(
        levels.where(levels != NO_DATA), categories=list(LEVELS), ordered=True
    )
    order = numpy.lexsort(
        (
            result["division_code"].astype(str).to_numpy(),
            -result["area"].to_numpy(),
            result["level"].notna().to_numpy(),
        )
    )
    result = result.iloc[order].reset_index(drop=True)
    result["draw_order"] = numpy.arange(len(result))
    return result[OUTPUT_COLUMNS]


def process_thinkhazard(data: ThinkHazardData) -> ProcessedData:
    """Process a loaded snapshot into one plot-ready frame per hazard type.

    Raises:
        ValueError: If the CRS is not EPSG:4326, a key is duplicated, or a
            hazard level is not recognised.
    """
    boundaries = data.boundaries
    if boundaries.crs is None or boundaries.crs.to_epsg() != 4326:
        raise ValueError(f"boundaries must be EPSG:4326, got {boundaries.crs}")
    _check_unique(boundaries, "boundaries")
    for name, table in data.hazards.items():
        _check_unique(table, f"hazard {name}")

    repaired, repaired_count = repair_geometry(boundaries)
    split, split_codes, exempt_codes = split_antimeridian(repaired)
    prepared = add_area(split)

    frames: dict[str, geopandas.GeoDataFrame] = {}
    dropped_boundaries: dict[str, tuple[str, ...]] = {}
    dropped_levels: dict[str, tuple[str, ...]] = {}
    for name, table in data.hazards.items():
        joined, no_level, no_boundary = join_hazard(prepared, table)
        if no_level:
            dropped_boundaries[name] = tuple(no_level)
        if no_boundary:
            dropped_levels[name] = tuple(no_boundary)
        if no_level or no_boundary:
            logger.warning(
                "%s: dropped %d boundaries without levels %s and %d level rows "
                "without boundaries %s",
                name,
                len(no_level),
                no_level,
                len(no_boundary),
                no_boundary,
            )
        frames[name] = order_levels(joined)

    if repaired_count:
        logger.warning("repaired %d invalid geometries", repaired_count)
    report = ProcessingReport(
        repaired_geometries=repaired_count,
        antimeridian_split=tuple(split_codes),
        antimeridian_exempt=tuple(exempt_codes),
        dropped_boundaries=dropped_boundaries,
        dropped_levels=dropped_levels,
    )
    return ProcessedData(frames, report, data.source_info)
