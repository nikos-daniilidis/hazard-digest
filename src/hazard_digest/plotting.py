"""Static choropleth maps of `Layer` objects, from any source.

Maps are drawn with `matplotlib.figure.Figure` directly, not `pyplot`, so no
figure stays registered globally and nothing needs closing after a save.
"""

import logging
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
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

from hazard_digest.layers import Layer
from hazard_digest.regions import (
    DENSIFY_DEGREES,
    Region,
    View,
    drawable_area,
    fit_view,
    get_region,
    land_polygons,
    window_box,
)

logger = logging.getLogger(__name__)

SEA_COLOUR = "#dbeaf5"
EDGE_DARKENING = 0.72
OUTLINE_COLOUR = "black"
OUTLINE_WIDTH = 1.2
LAND_COLOUR = "#f6f4ee"
COAST_COLOUR = "#6b6b6b"
COAST_WIDTH = 0.4
REGION_EDGE_WIDTH = 0.3
GLOBE_EDGE_WIDTH = 0.2
REGION_WIDTH_INCHES = 10.0
GLOBE_WIDTH_INCHES = 12.0
HEADER_INCHES = 0.55
FOOTER_INCHES = 1.0
NOTE_LINE_INCHES = 0.18
LEGEND_ROW_INCHES = 0.22
ONE_ROW_LEGEND_CHARS = 60
WRAPPED_LEGEND_COLUMNS = 3
PANEL_GAP_INCHES = 0.2
OUTPUT_ROOT = Path("outputs")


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


def _edge_colour(colour: str) -> str:
    red, green, blue = (channel * EDGE_DARKENING for channel in to_rgb(colour))
    return to_hex((red, green, blue))


def region_title(region: Region) -> str:
    """Display name of a region; AR6 regions show their acronym too."""
    if region.kind == "ar6":
        return f"{region.name} ({region.id.split(':', 1)[1]})"
    return region.name


def output_path(out_dir: Path, version: str | None, region: Region, hazard: str) -> Path:
    """`<out_dir>/[<version>/]<region-slug>/<hazard>.png`; `ar6:SAH` is `ar6-sah`."""
    slug = region.id.replace(":", "-").lower()
    folder = Path(out_dir) / version if version else Path(out_dir)
    return folder / slug / f"{hazard}.png"


@dataclass(frozen=True)
class _Panel:
    """The text under one map and the room it needs."""

    layer: Layer
    notes: tuple[str, ...]
    columns: int
    footer: float


def _panel(layer: Layer, region: Region, outlines: Layer | None) -> _Panel:
    """Notes, legend layout and footer height of a layer's panel."""
    legend_size = len(layer.legend)
    one_row = sum(len(entry.label) for entry in layer.legend) <= ONE_ROW_LEGEND_CHARS
    columns = legend_size if one_row else WRAPPED_LEGEND_COLUMNS
    notes = list(layer.notes)
    # Outlines of another source need their own attribution.
    if outlines is not None and outlines.source != layer.source and outlines.outline_note:
        notes.append(outlines.outline_note)
    if region.attribution and region.attribution not in notes:
        notes.append(region.attribution)
    footer = (
        FOOTER_INCHES
        + NOTE_LINE_INCHES * (len(notes) - 1)
        + LEGEND_ROW_INCHES * (math.ceil(legend_size / columns) - 1)
    )
    return _Panel(layer, tuple(notes), columns, footer)


def _draw_map(
    ax: Axes,
    layer: Layer,
    region: Region,
    view: View,
    outlines: Layer | None,
    curved_outline: bool,
) -> None:
    """Draw the sea, land, the layer, coastline, unit outlines and region outline."""
    selected = select_for_view(layer.frame, view).to_crs(view.crs)
    xmin, ymin, xmax, ymax = view.extent
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    ax.set_aspect("equal")
    ax.set_axis_off()
    _draw_sea(ax, region, view)
    land = (
        select_for_view(land_polygons(), view).to_crs(view.crs) if layer.land else None
    )
    if land is not None and len(land):
        land.geometry.plot(ax=ax, color=LAND_COLOUR, linewidth=0, zorder=0.5)

    edge_width = GLOBE_EDGE_WIDTH if region.kind == "globe" else REGION_EDGE_WIDTH
    if len(selected):
        colours = {entry.category: entry.colour for entry in layer.legend}
        faces = [colours[category] for category in selected["category"]]
        selected.geometry.plot(
            ax=ax,
            color=faces,
            edgecolor=[_edge_colour(c) for c in faces],
            linewidth=edge_width,
        )
    for entry in layer.legend:
        hatched = selected[selected["category"] == entry.category] if entry.hatch else None
        if hatched is not None and len(hatched):
            hatched.geometry.plot(
                ax=ax,
                facecolor="none",
                edgecolor=_edge_colour(entry.colour),
                linewidth=edge_width,
                hatch=entry.hatch,
            )
    if land is not None and len(land):
        land.boundary.plot(ax=ax, color=COAST_COLOUR, linewidth=COAST_WIDTH, zorder=1.5)
    if outlines is not None:
        units = select_for_view(outlines.frame, view).to_crs(view.crs)
        if len(units):
            units.boundary.plot(ax=ax, color=OUTLINE_COLOUR, linewidth=outlines.outline_width)
    if region.outline is not None:
        shape = region.outline
        if curved_outline:
            shape = shapely.segmentize(shape, DENSIFY_DEGREES)
        outline = geopandas.GeoSeries([shape], crs="EPSG:4326").to_crs(view.crs)
        outline.boundary.plot(ax=ax, color=OUTLINE_COLOUR, linewidth=OUTLINE_WIDTH)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)


def _draw_figure(
    layers: Sequence[Layer],
    region: Region,
    view: View,
    dpi: int,
    outlines: Layer | None,
) -> Figure:
    """One panel per layer, side by side over the same view."""
    panels = [_panel(layer, region, outlines) for layer in layers]
    curved = any(layer.curved_outline for layer in layers)
    xmin, ymin, xmax, ymax = view.extent
    width = GLOBE_WIDTH_INCHES if region.kind == "globe" else REGION_WIDTH_INCHES
    map_height = width * (ymax - ymin) / (xmax - xmin)
    footer = max(panel.footer for panel in panels)
    height = HEADER_INCHES + map_height + footer
    total = width * len(panels) + PANEL_GAP_INCHES * (len(panels) - 1)

    figure = Figure(figsize=(total, height), dpi=dpi, facecolor="white")
    for position, panel in enumerate(panels):
        layer = panel.layer
        left = position * (width + PANEL_GAP_INCHES) / total
        centre = left + width / total / 2
        ax = figure.add_axes((left, footer / height, width / total, map_height / height))
        _draw_map(ax, layer, region, view, outlines, curved)
        ax.set_title(f"{layer.title}: {region_title(region)}", fontsize=14, pad=10)

        patches = [
            Patch(
                facecolor=entry.colour,
                edgecolor=_edge_colour(entry.colour),
                hatch=entry.hatch,
                label=entry.label,
            )
            for entry in layer.legend
        ]
        legend = figure.legend(
            handles=patches,
            title=layer.legend_title,
            loc="upper center",
            bbox_to_anchor=(centre, (footer - 0.05) / height),
            ncol=panel.columns,
            frameon=False,
            fontsize=10,
        )
        figure.add_artist(legend)

        figure.text(
            centre,
            0.1 / height,
            "\n".join(panel.notes),
            ha="center",
            va="bottom",
            fontsize=7,
            color="#555555",
        )
    return figure


def plot_hazard(
    layer: Layer,
    region: Region,
    view: View,
    dpi: int = 150,
    outlines: Layer | None = None,
) -> Figure:
    """Draw one map: a layer over a region.

    Args:
        layer: What to draw. Not modified.
        region: Region being shown.
        view: Projection, extent and longitude window from `fit_view`.
        dpi: Resolution of the figure.
        outlines: A layer whose unit boundaries are drawn on top, lines only.

    Returns:
        The figure; the caller saves it.
    """
    return _draw_figure([layer], region, view, dpi, outlines)


def plot_comparison(
    first: Layer,
    second: Layer,
    region: Region,
    view: View,
    dpi: int = 150,
    outlines: Layer | None = None,
) -> Figure:
    """Draw two layers side by side over one region.

    The unit boundaries of one layer are drawn once on each panel. Each panel
    keeps its own title, legend and notes.

    Args:
        first: Left panel; takes precedence. Not modified.
        second: Right panel. Not modified.
        region: Region being shown.
        view: Projection, extent and longitude window from `fit_view`.
        dpi: Resolution of the figure.
        outlines: `first` or `second`, whose boundaries are drawn; by default
            `first`.

    Returns:
        The figure; the caller saves it.

    Raises:
        ValueError: `outlines` is neither of the two layers.
    """
    if outlines is None:
        outlines = first
    if outlines is not first and outlines is not second:
        raise ValueError("outlines must be one of the two compared layers")
    return _draw_figure([first, second], region, view, dpi, outlines)


def _save(figure: Figure, path: Path, dpi: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=dpi, bbox_inches="tight", facecolor="white")
    logger.info("wrote %s", path)


def plot_hazards(
    layers: Iterable[Layer],
    regions: Iterable[str] = ("globe",),
    out_dir: Path | None = None,
    projection: str | None = None,
    dpi: int = 150,
) -> list[Path]:
    """Write one PNG per region and layer.

    Args:
        layers: Layers from a source's adapter.
        regions: Region ids (`globe`, `africa`, `ar6:SAH`, ...).
        out_dir: Source-level output root; by default `outputs/<source>`.
        projection: Any CRS `pyproj` accepts, replacing the default projection.
        dpi: Resolution of the PNGs.

    Returns:
        The files written.

    Raises:
        ValueError: A region is unknown or has no data in a layer's source, or
            the projection is invalid. Raised before any file is written.
    """
    wanted = list(layers)
    ids = list(dict.fromkeys(regions))
    chosen = {
        source: [get_region(r, source) for r in ids]
        for source in dict.fromkeys(layer.source for layer in wanted)
    }
    views = {
        region.id: fit_view(region, projection) for found in chosen.values() for region in found
    }

    written = []
    for position in range(len(ids)):
        for layer in wanted:
            region = chosen[layer.source][position]
            figure = plot_hazard(layer, region, views[region.id], dpi)
            root = out_dir if out_dir is not None else OUTPUT_ROOT / layer.source
            path = output_path(root, layer.version, region, layer.hazard)
            _save(figure, path, dpi)
            written.append(path)
    return written


def plot_comparisons(
    pairs: Iterable[tuple[Layer, Layer]],
    regions: Iterable[str] = ("globe",),
    out_dir: Path | None = None,
    projection: str | None = None,
    dpi: int = 150,
    outlines: str | None = None,
) -> list[Path]:
    """Write one two-panel PNG per region and pair of layers.

    Args:
        pairs: Layers to compare; the first of each pair takes precedence and
            names the file.
        regions: Region ids (`globe`, `africa`, `ar6:SAH`, ...).
        out_dir: Output root; by default `outputs/compare/<first>-vs-<second>`.
            Below it, files are under the snapshot id of whichever layer has one.
        projection: Any CRS `pyproj` accepts, replacing the default projection.
        dpi: Resolution of the PNGs.
        outlines: Source whose unit boundaries are drawn on both panels; by
            default that of the first layer of each pair.

    Returns:
        The files written.

    Raises:
        ValueError: A region is unknown or has no data in one of the sources,
            `outlines` is not one of the two sources, or the projection is invalid. Raised before any file is written.
    """
    wanted = list(pairs)
    ids = list(dict.fromkeys(regions))
    for first, second in wanted:
        if outlines not in (None, first.source, second.source):
            raise ValueError(
                f"--outlines must be {first.source} or {second.source}, not {outlines}"
            )
    # Looked up for every source: a region must have data in both.
    for source in dict.fromkeys(layer.source for pair in wanted for layer in pair):
        for region_id in ids:
            get_region(region_id, source)
    chosen = [get_region(r, wanted[0][0].source) for r in ids] if wanted else []
    views = {region.id: fit_view(region, projection) for region in chosen}

    written = []
    for region in chosen:
        for first, second in wanted:
            chosen_outlines = second if outlines == second.source else first
            figure = plot_comparison(
                first, second, region, views[region.id], dpi, chosen_outlines
            )
            root = out_dir if out_dir is not None else (
                OUTPUT_ROOT / "compare" / f"{first.source}-vs-{second.source}"
            )
            path = output_path(root, first.version or second.version, region, first.hazard)
            _save(figure, path, dpi)
            written.append(path)
    return written
