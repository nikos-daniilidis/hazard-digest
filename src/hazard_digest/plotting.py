"""Static choropleth maps of ThinkHazard! hazard levels.

Maps are drawn with `matplotlib.figure.Figure` directly, not `pyplot`, so no
figure stays registered globally and nothing needs closing after a save.
"""

import logging
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import cast

import geopandas
import numpy
import pandas
import shapely
from matplotlib.axes import Axes
from matplotlib.colors import to_hex, to_rgb
from matplotlib.figure import Figure
from matplotlib.patches import Patch, Rectangle
from matplotlib.patches import Polygon as PolygonPatch
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from hazard_digest.processing import ProcessedData
from hazard_digest.regions import (
    DENSIFY_DEGREES,
    Region,
    View,
    drawable_area,
    fit_view,
    get_region,
    window_box,
)
from hazard_digest.vocabulary import HAZARD_TYPES, hazard_names, level_names, no_data

logger = logging.getLogger(__name__)

# ColorBrewer YlOrRd, 4 classes, for VLO..HIG; light grey for no data.
LEVEL_COLOURS = dict(zip(level_names(), ("#ffffb2", "#fecc5c", "#fd8d3c", "#e31a1c"), strict=True))
NO_DATA_COLOUR = "#d0d0d0"
SEA_COLOUR = "#dbeaf5"
EDGE_DARKENING = 0.72
OUTLINE_COLOUR = "black"
OUTLINE_WIDTH = 1.2
REGION_EDGE_WIDTH = 0.3
GLOBE_EDGE_WIDTH = 0.2
REGION_WIDTH_INCHES = 10.0
GLOBE_WIDTH_INCHES = 12.0
HEADER_INCHES = 0.55
FOOTER_INCHES = 1.0
ATTRIBUTION_INCHES = 0.18
SOURCE_TEXT = "Source: ThinkHazard! (GFDRR), ADM1 hazard levels"
LEGEND_TITLE = "Hazard level"
OUTPUT_ROOT = Path("outputs/thinkhazard")


def _polygonal(geometry: BaseGeometry) -> BaseGeometry | None:
    """The polygon parts of a geometry, or None when there are none."""
    if geometry.is_empty:
        return None
    if isinstance(geometry, Polygon | MultiPolygon):
        return geometry
    polygons = [
        part
        for part in shapely.get_parts(geometry)
        if isinstance(part, Polygon) and part.area > 0
    ]
    if not polygons:
        return None
    return polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)


def select_for_view(frame: geopandas.GeoDataFrame, view: View) -> geopandas.GeoDataFrame:
    """Select and clip divisions to the view's longitude window, for drawing.

    Each division is tried at longitude shifts of -360, 0 and +360 degrees; the
    copies that fall in the window are kept and cut to `drawable_area`. This
    stops a division that straddles the projection seam from being drawn as a
    smear, and one that covers the antipode from filling the map.
    The input is not modified; row order (`draw_order`) is kept. Without a
    window (the globe) the frame is returned as a copy.
    """
    if view.window is None:
        return frame.copy()
    area = drawable_area(view)
    shapely.prepare(area)
    pieces = []
    for shift in (-360.0, 0.0, 360.0):
        shifted = frame.geometry.translate(xoff=shift)
        nearby = numpy.asarray(shifted.intersects(area))
        if not nearby.any():
            continue
        part = frame.loc[nearby].copy()
        clipped = cast(geopandas.GeoSeries, shifted[nearby]).intersection(area)
        pieces_geometry: list[BaseGeometry | None] = [_polygonal(g) for g in clipped]
        part["geometry"] = geopandas.GeoSeries(
            pieces_geometry, index=part.index, crs=frame.crs  # type: ignore[arg-type]
        )
        part["_position"] = numpy.flatnonzero(nearby)
        pieces.append(part)
    if not pieces:
        return frame.iloc[0:0].copy()
    combined = pandas.concat(pieces)
    combined = combined.loc[combined.geometry.notna() & ~combined.geometry.is_empty]
    combined = combined.sort_values("_position", kind="stable").drop(columns="_position")
    return geopandas.GeoDataFrame(combined, geometry="geometry", crs=frame.crs)


def _draw_sea(ax: Axes, region: Region, view: View) -> None:
    """Colour the water under the divisions: the whole map, or the world's outline."""
    if region.kind != "globe":
        xmin, ymin, xmax, ymax = view.extent
        ax.add_patch(
            Rectangle((xmin, ymin), xmax - xmin, ymax - ymin, color=SEA_COLOUR, zorder=0)
        )
        return
    world = shapely.segmentize(window_box(view.window or (-180.0, 180.0)), DENSIFY_DEGREES)
    projected = geopandas.GeoSeries([world], crs="EPSG:4326").to_crs(view.crs).iloc[0]
    coordinates = shapely.get_coordinates(projected)
    # A projection that cannot show the whole world keeps a white background.
    if numpy.isfinite(coordinates).all():
        ax.add_patch(PolygonPatch(coordinates, color=SEA_COLOUR, linewidth=0, zorder=0))


def level_colours(levels: Iterable[object]) -> list[str]:
    """Face colour per level code; missing or unknown levels get the no-data grey."""
    return [
        LEVEL_COLOURS.get(level, NO_DATA_COLOUR) if isinstance(level, str) else NO_DATA_COLOUR
        for level in levels
    ]


def _edge_colour(colour: str) -> str:
    red, green, blue = (channel * EDGE_DARKENING for channel in to_rgb(colour))
    return to_hex((red, green, blue))


def region_title(region: Region) -> str:
    """Display name of a region; AR6 regions show their acronym too."""
    if region.kind == "ar6":
        return f"{region.name} ({region.id.split(':', 1)[1]})"
    return region.name


def output_path(out_dir: Path, snapshot_id: str, region: Region, hazard_type: str) -> Path:
    """`<out_dir>/<snapshot_id>/<region-slug>/<hazard_type>.png`; `ar6:SAH` is `ar6-sah`."""
    slug = region.id.replace(":", "-").lower()
    return Path(out_dir) / snapshot_id / slug / f"{hazard_type}.png"


def plot_hazard(
    frame: geopandas.GeoDataFrame,
    hazard_type: str,
    region: Region,
    snapshot_id: str,
    view: View,
    dpi: int = 150,
) -> Figure:
    """Draw one map: a hazard type over a region.

    Args:
        frame: Processed frame in EPSG:4326 with `level` and `draw_order`,
            rows in drawing order. Not modified.
        hazard_type: Hazard code, used for the title.
        region: Region being shown.
        snapshot_id: Snapshot the data came from, shown in the annotation.
        view: Projection, extent and longitude window from `fit_view`.
        dpi: Resolution of the figure.

    Returns:
        The figure; the caller saves it.
    """
    selected = select_for_view(frame, view).to_crs(view.crs)
    is_globe = region.kind == "globe"

    xmin, ymin, xmax, ymax = view.extent
    width = GLOBE_WIDTH_INCHES if is_globe else REGION_WIDTH_INCHES
    map_height = width * (ymax - ymin) / (xmax - xmin)
    footer = FOOTER_INCHES + (ATTRIBUTION_INCHES if region.attribution else 0.0)
    height = HEADER_INCHES + map_height + footer

    figure = Figure(figsize=(width, height), dpi=dpi, facecolor="white")
    ax = figure.add_axes((0.0, footer / height, 1.0, map_height / height))
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    ax.set_aspect("equal")
    ax.set_axis_off()
    _draw_sea(ax, region, view)

    if len(selected):
        faces = level_colours(selected["level"].astype(object))
        edge_width = GLOBE_EDGE_WIDTH if is_globe else REGION_EDGE_WIDTH
        selected.geometry.plot(
            ax=ax,
            color=faces,
            edgecolor=[_edge_colour(c) for c in faces],
            linewidth=edge_width,
        )
    if region.outline is not None:
        outline = geopandas.GeoSeries([region.outline], crs="EPSG:4326").to_crs(view.crs)
        outline.boundary.plot(ax=ax, color=OUTLINE_COLOUR, linewidth=OUTLINE_WIDTH)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)

    hazard = hazard_names().get(hazard_type, hazard_type)
    ax.set_title(f"{hazard} hazard level: {region_title(region)}", fontsize=14, pad=10)

    patches = [Patch(facecolor=c, edgecolor=_edge_colour(c), label=level_names()[k])
               for k, c in LEVEL_COLOURS.items()]
    patches.append(
        Patch(facecolor=NO_DATA_COLOUR, edgecolor=_edge_colour(NO_DATA_COLOUR), label=no_data()[1])
    )
    legend = figure.legend(
        handles=patches,
        title=LEGEND_TITLE,
        loc="upper center",
        bbox_to_anchor=(0.5, (footer - 0.05) / height),
        ncol=len(patches),
        frameon=False,
        fontsize=10,
    )
    figure.add_artist(legend)

    lines = [f"{SOURCE_TEXT} · snapshot {snapshot_id}"]
    if region.attribution:
        lines.append(region.attribution)
    figure.text(
        0.5, 0.1 / height, "\n".join(lines), ha="center", va="bottom", fontsize=7, color="#555555"
    )
    return figure


def plot_hazards(
    processed: ProcessedData,
    regions: Iterable[str] = ("globe",),
    hazard_types: Iterable[str] | None = None,
    out_dir: Path = OUTPUT_ROOT,
    projection: str | None = None,
    dpi: int = 150,
) -> list[Path]:
    """Write one PNG per region and hazard type.

    Args:
        processed: Output of `process_thinkhazard`; its `source_info` must hold
            `snapshot_id`.
        regions: Region ids (`globe`, `africa`, `ar6:SAH`, ...).
        hazard_types: Hazard codes; by default all those in `processed`.
        out_dir: Source-level output root.
        projection: Any CRS `pyproj` accepts, replacing the default projection.
        dpi: Resolution of the PNGs.

    Returns:
        The files written.

    Raises:
        ValueError: A region or hazard type is unknown, or the projection is
            invalid. Raised before any file is written.
    """
    snapshot_id = str(processed.source_info["snapshot_id"])
    chosen = [get_region(r) for r in dict.fromkeys(regions)]
    wanted = list(dict.fromkeys(hazard_types)) if hazard_types is not None else list(processed.hazards)
    unknown = [h for h in wanted if h not in HAZARD_TYPES or h not in processed.hazards]
    if unknown:
        raise ValueError(f"Unknown or unavailable hazard types: {', '.join(unknown)}")
    views = {region.id: fit_view(region, projection) for region in chosen}

    written = []
    for region in chosen:
        for hazard_type in wanted:
            figure = plot_hazard(
                processed.hazards[hazard_type], hazard_type, region, snapshot_id,
                views[region.id], dpi,
            )
            path = output_path(out_dir, snapshot_id, region, hazard_type)
            path.parent.mkdir(parents=True, exist_ok=True)
            figure.savefig(path, dpi=dpi, bbox_inches="tight", facecolor="white")
            written.append(path)
            logger.info("wrote %s", path)
    return written
