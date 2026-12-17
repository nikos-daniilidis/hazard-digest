"""Regions to plot (globe, continents, IPCC AR6 regions) and how to view them.

A region selects a *view*, not data: all divisions are drawn and the map extent
is fitted to the region. `fit_view` turns a region into a projection, a
projected extent and a longitude window; `drawable_area` turns these into the
part of the world that divisions are clipped to for drawing.
"""

import difflib
import math
import warnings
from dataclasses import dataclass
from functools import cache
from importlib import resources

import geopandas
import numpy
import shapely
from pyproj import CRS, Transformer
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

from hazard_digest.vocabulary import (
    DEFAULT_SOURCE,
    OCEAN_SOURCES,
    check_source,
    load_reference,
)

GLOBE_ID = "globe"
AR6_PREFIX = "ar6:"
AR6_ATTRIBUTION = (
    "Region outline: IPCC AR6 WGI reference regions "
    "(Iturbide et al. 2022, CC BY 4.0)"
)
GLOBE_CRS = "+proj=robin +lon_0=0"
POLAR_LATITUDE = 60.0
MAX_CENTRED_SPAN = 180.0
DENSIFY_DEGREES = 0.5
SEAM_EPSILON = 1e-6  # degrees, about 10 cm
ANTIPODE_HALF_SIZE = 5.0  # degrees
PAD_FRACTION = 0.05
GLOBE_PAD_FRACTION = 0.02


@dataclass(frozen=True)
class Region:
    """A place to draw.

    Attributes:
        id: Stable identifier, e.g. `globe`, `africa`, `ar6:SAH`.
        name: Display name, e.g. `Sahara`.
        kind: `globe`, `continent` or `ar6`.
        view: EPSG:4326 geometry the view is fitted to. Longitudes may run
            past 180 for a continent or ocean that crosses the antimeridian.
        outline: Geometry drawn on top of the map; AR6 regions only.
        attribution: Citation text required by the licence; AR6 regions only.
        ocean: An AR6 ocean region, plottable only for sources in `OCEAN_SOURCES`.
    """

    id: str
    name: str
    kind: str
    view: BaseGeometry
    outline: BaseGeometry | None = None
    attribution: str | None = None
    ocean: bool = False


@dataclass(frozen=True)
class View:
    """Projection, projected extent and longitude window for one region.

    Attributes:
        crs: Projection the map is drawn in.
        extent: `(xmin, ymin, xmax, ymax)` in projected units, padded.
        window: `(lon_0 - 180, lon_0 + 180)`, the 360 degrees of longitude
            that end at the projection's seam, used to shift and clip
            divisions for drawing; `None` for the default globe.
    """

    crs: CRS
    extent: tuple[float, float, float, float]
    window: tuple[float, float] | None


@cache
def ar6_outlines() -> geopandas.GeoDataFrame:
    """The AR6 reference regions indexed by acronym. Do not modify."""
    path = resources.files("hazard_digest.reference").joinpath("ar6_regions.geojson")
    with resources.as_file(path) as file:
        return geopandas.read_file(file).set_index("Acronym")


@cache
def land_polygons() -> geopandas.GeoDataFrame:
    """Natural Earth 50m land in EPSG:4326, for coastlines. Do not modify."""
    path = resources.files("hazard_digest.reference").joinpath("ne_50m_land.geojson")
    with resources.as_file(path) as file:
        return geopandas.read_file(file)[["geometry"]]


def _join_at_antimeridian(shape: BaseGeometry) -> BaseGeometry:
    """Move the western part of a shape cut at 180 degrees east of it, and merge."""
    west, _, east, _ = shape.bounds
    if not isinstance(shape, MultiPolygon) or west > -180 or east < 180:
        return shape
    return shapely.union_all(
        [shapely.transform(p, lambda c: c + (360, 0)) if p.bounds[2] < 0 else p for p in shape.geoms]
    )


@cache
def _registry() -> dict[str, Region]:
    """All plottable regions by id, in listing order."""
    regions = [
        Region(GLOBE_ID, "Globe", "globe", box(-180, -90, 180, 90)),
    ]
    for key, entry in load_reference("continents.toml")["continent"].items():
        view = box(entry["lon_min"], entry["lat_min"], entry["lon_max"], entry["lat_max"])
        regions.append(Region(key, entry["name"], "continent", view))
    geometry = ar6_outlines().geometry
    for acronym, entry in sorted(load_reference("ar6_regions.toml")["region"].items()):
        ocean = entry["type"] == "Ocean"
        shape = geometry[acronym]
        if ocean:
            shape = shapely.segmentize(_join_at_antimeridian(shape), DENSIFY_DEGREES)
        regions.append(
            Region(
                f"{AR6_PREFIX}{acronym}",
                entry["name"],
                "ar6",
                shape,
                outline=shape,
                attribution=AR6_ATTRIBUTION,
                ocean=ocean,
            )
        )
    return {region.id: region for region in regions}


def list_regions(source: str = DEFAULT_SOURCE) -> list[Region]:
    """Plottable regions with data in `source`: the globe, continents, then AR6 by acronym.

    Raises:
        ValueError: If the source is unknown.
    """
    check_source(source)
    return [r for r in _registry().values() if source in OCEAN_SOURCES or not r.ocean]


def get_region(region_id: str, source: str = DEFAULT_SOURCE) -> Region:
    """Look up a region by id, ignoring case.

    Args:
        region_id: `globe`, a continent id or `ar6:<ACRONYM>`.
        source: Data source the region is to be plotted for.

    Returns:
        The region.

    Raises:
        ValueError: The id is unknown (close matches are listed), or it is an
            AR6 ocean region and the source has no ocean data.
    """
    registry = {region.id: region for region in list_regions(source)}
    by_lower = {key.lower(): key for key in registry}
    key = by_lower.get(region_id.strip().lower())
    if key is not None:
        return registry[key]

    lowered = region_id.strip().lower()
    if any(k.lower() == lowered for k in _registry()):
        raise ValueError(
            f"{region_id!r} is an ocean region; ocean regions have no "
            "ThinkHazard! data"
        )
    close = [k for k in by_lower if lowered and lowered in k][:5]
    close += [
        k
        for k in difflib.get_close_matches(lowered, list(by_lower), n=5, cutoff=0.5)
        if k not in close
    ]
    close = close[:5]
    hint = f" Close matches: {', '.join(by_lower[c] for c in close)}." if close else ""
    raise ValueError(f"Unknown region {region_id!r}.{hint}")


def _project_crs(region: Region) -> CRS:
    """Default projection for a region: Robinson for the globe, else Lambert."""
    if region.kind == "globe":
        return CRS.from_user_input(GLOBE_CRS)
    lon_min, lat_min, lon_max, lat_max = region.view.bounds
    mid_lat = (lat_min + lat_max) / 2
    mid_lon = (lon_min + lon_max) / 2
    lat_0 = math.copysign(90.0, mid_lat) if abs(mid_lat) >= POLAR_LATITUDE else mid_lat
    lon_0 = mid_lon if lon_max - lon_min <= MAX_CENTRED_SPAN else 0.0
    return CRS.from_user_input(
        f"+proj=laea +lat_0={lat_0:.6f} +lon_0={lon_0:.6f} +datum=WGS84 +units=m"
    )


def _central_meridian(crs: CRS) -> float:
    """Longitude at the centre of a projection; 0 when the CRS does not say."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # pyproj warns that PROJ strings lose detail
        try:
            return float(crs.to_dict().get("lon_0", 0.0))
        except (TypeError, ValueError):
            return 0.0


def fit_view(region: Region, projection: str | None = None) -> View:
    """Fit the projection, extent and longitude window to a region.

    Args:
        region: Region to view.
        projection: Any CRS that `pyproj.CRS.from_user_input` accepts; replaces
            the default projection.

    Returns:
        The view. The extent depends only on the region's view geometry, never
        on the data.

    Raises:
        ValueError: The projection is invalid or the view cannot be projected.
    """
    try:
        crs = (
            CRS.from_user_input(projection)
            if projection is not None
            else _project_crs(region)
        )
    except Exception as error:  # pyproj raises CRSError, a ValueError subclass
        raise ValueError(f"Invalid projection {projection!r}: {error}") from error

    boundary = shapely.segmentize(region.view.boundary, DENSIFY_DEGREES)
    coordinates = shapely.get_coordinates(boundary)
    transformer = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    x, y = transformer.transform(coordinates[:, 0], coordinates[:, 1])
    finite = numpy.isfinite(x) & numpy.isfinite(y)
    if not finite.any():
        raise ValueError(f"Region {region.id!r} cannot be projected to this CRS")
    xmin, xmax = float(x[finite].min()), float(x[finite].max())
    ymin, ymax = float(y[finite].min()), float(y[finite].max())

    fraction = GLOBE_PAD_FRACTION if region.kind == "globe" else PAD_FRACTION
    pad_x = (xmax - xmin) * fraction
    pad_y = (ymax - ymin) * fraction
    extent = (xmin - pad_x, ymin - pad_y, xmax + pad_x, ymax + pad_y)
    if region.kind == "globe" and projection is None:
        window = None
    else:
        lon_0 = _central_meridian(crs)
        window = (lon_0 - 180.0, lon_0 + 180.0)
    return View(crs=crs, extent=extent, window=window)


def window_box(window: tuple[float, float]) -> Polygon:
    """The polygon of a longitude window, full height.

    It is drawn fractionally inside the window: a vertex exactly on the seam
    can be projected to either side of the map.
    """
    return box(window[0] + SEAM_EPSILON, -90.0, window[1] - SEAM_EPSILON, 90.0)


def _antipode_latitude(crs: CRS) -> float | None:
    """Latitude of the antipode of a Lambert azimuthal equal-area centre, else None."""
    operation = crs.coordinate_operation
    if operation is None or not operation.method_name.startswith("Lambert Azimuthal Equal Area"):
        return None
    for parameter in operation.params:
        if parameter.name == "Latitude of natural origin":
            return -float(parameter.value)
    return None


def drawable_area(view: View) -> BaseGeometry:
    """The part of the world, in longitude and latitude, that can be drawn in a view.

    This is the longitude window. For a Lambert azimuthal equal-area view it
    also leaves out a box around the antipode of the centre: a polygon covering
    that point is turned inside out by the projection and fills the whole map.
    The antipode is on the seam meridian, so the box has a half at each end of
    the window; near a pole it is a band across the window.

    Args:
        view: A view with a longitude window.

    Returns:
        The area to clip divisions to.

    Raises:
        ValueError: The view has no window.
    """
    if view.window is None:
        raise ValueError("A view without a window has no drawable area")
    window = window_box(view.window)
    latitude = _antipode_latitude(view.crs)
    if latitude is None:
        return window
    west, east = view.window
    south = max(latitude - ANTIPODE_HALF_SIZE, -90.0)
    north = min(latitude + ANTIPODE_HALF_SIZE, 90.0)
    if south == -90.0 or north == 90.0:
        hole: BaseGeometry = box(west, south, east, north)
    else:
        hole = shapely.union_all(
            [box(x - ANTIPODE_HALF_SIZE, south, x + ANTIPODE_HALF_SIZE, north) for x in view.window]
        )
    # Densified so that the cut edges stay curved once projected.
    return shapely.segmentize(window.difference(hole), DENSIFY_DEGREES)
