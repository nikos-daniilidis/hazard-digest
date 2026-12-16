"""IPCC AR6 adapter: projected change of climatic impact-drivers as map layers.

The table and the region outlines are joined in memory only; a map made from
them may not be shared (see `data/assets/NOTICE.md`).
"""

from collections.abc import Sequence
from pathlib import Path

import geopandas
import shapely

from hazard_digest.layers import Layer, LegendEntry
from hazard_digest.regions import AR6_ATTRIBUTION, DENSIFY_DEGREES, ar6_outlines
from hazard_digest.sources.ar6_cid import CATEGORIES, Ar6CidData, load_ar6_cid
from hazard_digest.vocabulary import hazard_names

SOURCE = "ar6"
# Table categories to fills: ColorBrewer PuOr, orange for increase and purple
# for decrease, so that neither reads as good or bad.
CATEGORY_STYLES: dict[str, tuple[str, str | None]] = dict(
    zip(
        CATEGORIES,
        (
            ("#e66101", None),
            ("#fdb863", None),
            ("#e8e6df", None),
            ("#b2abd2", None),
            ("#5e3c99", None),
            ("#ffffff", "///"),
        ),
        strict=True,
    )
)
NOT_ASSESSED = LegendEntry("not-assessed", "Not assessed", "#bdbdbd")
LEGEND_TITLE = "Projected change"
PERIOD_TEXT = (
    "Projected change, mid-21st century · RCP4.5 / SSP2-4.5 / SRES A1B or above"
)
CITATION_TEXT = (
    "IPCC AR6 WGI Technical Summary, Table TS.5 (Arias et al., 2021), "
    "doi:10.1017/9781009157896.002 · arrows, asterisks and footnotes left out"
)
LICENCE_TEXT = "CC BY-NC-ND 4.0, local use only, do not share"
OUTLINE_TEXT = (
    "Lines: IPCC AR6 WGI reference regions (Iturbide et al. 2022, CC BY 4.0)"
)
# Few, large units, so their lines can be heavier than those of divisions.
OUTLINE_WIDTH = 0.6


def ar6_layers(data: Ar6CidData, hazards: Sequence[str]) -> list[Layer]:
    """One layer per climatic impact-driver.

    Regions without an outline are left out and named in the notes. A driver
    that the table gives for ocean regions only also gets the land regions, as
    "Not assessed", so that land stays visible.

    Args:
        data: Output of `load_ar6_cid`. Not modified.
        hazards: Hazard codes of `ar6_hazards.toml`.

    Returns:
        The layers, in the order of `hazards`.

    Raises:
        ValueError: A hazard code is unknown.
    """
    names = hazard_names(SOURCE)
    wanted = list(dict.fromkeys(hazards))
    unknown = [h for h in wanted if h not in names]
    if unknown:
        raise ValueError(f"Unknown or unavailable hazard types: {', '.join(unknown)}")

    codes = dict(zip(data.region_codes["region"], data.region_codes["ar6_code"], strict=True))
    table = data.table.assign(code=data.table["Region"].map(codes))
    outlines = ar6_outlines().geometry
    land = [c for c in dict.fromkeys(table.loc[table["CID type"] != "", "code"]) if c]
    categories = tuple(
        LegendEntry(category, category, colour, hatch)
        for category, (colour, hatch) in CATEGORY_STYLES.items()
    )

    layers = []
    for hazard in wanted:
        rows = table[table["Climatic impact-driver"] == names[hazard]]
        units = list(zip(rows["code"], rows["Category"], strict=True))
        legend = categories
        if (rows["CID type"] == "").all():
            units = [(code, NOT_ASSESSED.category) for code in land] + units
            legend = (*categories, NOT_ASSESSED)
        drawn = [(code, category) for code, category in units if code]
        frame = geopandas.GeoDataFrame(
            {"ar6_code": [c for c, _ in drawn], "category": [c for _, c in drawn]},
            geometry=shapely.segmentize(
                list(outlines.loc[[c for c, _ in drawn]]), DENSIFY_DEGREES
            ),
            crs="EPSG:4326",
        )

        notes = [PERIOD_TEXT, CITATION_TEXT, AR6_ATTRIBUTION]
        missing = rows.loc[rows["code"] == "", "Region"]
        if len(missing):
            notes.append(f"Not shown, no region outline: {', '.join(missing)}")
        notes.append(LICENCE_TEXT)
        layers.append(
            Layer(
                source=SOURCE,
                hazard=hazard,
                frame=frame,
                legend=legend,
                title=f"{names[hazard]}: projected change",
                legend_title=LEGEND_TITLE,
                notes=tuple(notes),
                curved_outline=True,
                outline_note=OUTLINE_TEXT,
                outline_width=OUTLINE_WIDTH,
            )
        )
    return layers


def load_ar6_layers(
    hazards: Sequence[str], data_dir: Path, snapshot_id: str | None = None
) -> list[Layer]:
    """Read the files under `<data_dir>/assets` and return their layers."""
    if snapshot_id is not None:
        raise ValueError("AR6 data has no snapshots")
    return ar6_layers(load_ar6_cid(Path(data_dir) / "assets"), hazards)
