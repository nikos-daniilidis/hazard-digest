"""What a data source hands to the renderer: one `Layer` per hazard.

The renderer in `plotting` knows only these classes. The adapters that build
them are in `hazard_digest.sources`.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import geopandas


@dataclass(frozen=True)
class LegendEntry:
    """One category of a layer: its code, legend label and fill."""

    category: str
    label: str
    colour: str
    hatch: str | None = None


@dataclass(frozen=True)
class Layer:
    """One hazard of one source, ready to draw.

    Attributes:
        source: Source name, e.g. `thinkhazard`; names the output folder.
        hazard: The source's own hazard code.
        frame: One shape and `category` per data unit in EPSG:4326, in draw order.
            Every category has an entry in `legend`.
        legend: Entries in legend order.
        title: Map title without the region.
        legend_title: Heading of the legend.
        notes: Lines under the legend: attribution, period, disclaimer.
        version: Snapshot id, or None for data that is not versioned.
        curved_outline: The unit edges are straight in longitude and latitude,
            so a region outline drawn over them must be densified to match.
        outline_note: Says whose unit boundaries are drawn, for a map of another
            layer that shows them.
        outline_width: Line width of those boundaries, in points.
        land: Draw the Natural Earth land under the units and its coastline over
            them, for data units that do not show where the land is.
    """

    source: str
    hazard: str
    frame: geopandas.GeoDataFrame
    legend: tuple[LegendEntry, ...]
    title: str
    legend_title: str
    notes: tuple[str, ...]
    version: str | None = None
    curved_outline: bool = False
    outline_note: str | None = None
    outline_width: float = 0.15
    land: bool = False


@dataclass(frozen=True)
class Adapter:
    """How to get layers from one source.

    Attributes:
        hazard_codes: The hazards the source has, in listing order.
        covers_ocean: Whether ocean regions can be plotted for it.
        load: `(hazard_codes, data_dir, snapshot_id)` to one layer per code.
        versioned: Whether the data has snapshots; `load` rejects a snapshot id
            otherwise.
    """

    hazard_codes: tuple[str, ...]
    covers_ocean: bool
    load: Callable[[Sequence[str], Path, str | None], list[Layer]]
    versioned: bool = False
