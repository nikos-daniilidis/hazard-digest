# Stage E: IPCC AR6 climatic impact-driver projections

Adds the projected direction of change of climatic impact-drivers (CIDs) per region, from Table TS.5 of the IPCC AR6 WGI Technical Summary. Each group (E1 to E5) is one session.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Source | Table TS.5 in the Cambridge University Press open access version | Published under CC BY-NC-ND 4.0 |
| Acquisition | The table is transcribed once and committed; nothing is downloaded at run time | The table is a graphic in a published report and does not change |
| Location | `data/assets/`, not the package | Keeps non-MIT, non-commercial data out of the installed package |
| IPCC content | `ipcc_ar6_ts5_table.csv` holds only what the table shows, in the table's own wording | The licence does not allow sharing adapted material |
| Our content | Region codes and the EU Taxonomy mapping are separate files under CC BY 4.0 | Keeps the two licences apart |
| Scenario | No scenario column | The table is one combined assessment (mid-century, RCP4.5 / SSP2-4.5 / SRES A1B or above) |
| Left out | Arrows, asterisks and footnote numbers | Only projected change is in scope. The notice says they are missing |

## Files

Licences, disclaimer and citation are in [`data/assets/NOTICE.md`](../../data/assets/NOTICE.md). All files are UTF-8 CSV with a header row.

| File | Rows | Columns |
|---|---|---|
| `ipcc_ar6_ts5_table.csv` | 1602 | `Region`, `Continent / group`, `CID type`, `Climatic impact-driver`, `Category` |
| `ar6_region_codes.csv` | 63 | `region`, `ar6_code` |
| `cid_eu_taxonomy.csv` | 35 | `climatic_impact_driver`, `eu_taxonomy_hazard`, `eu_hazard_group` |

- 51 land regions have 30 drivers each, and 12 ocean regions have 6 each. `(Region, Climatic impact-driver)` is unique.
- `CID type` is empty for ocean regions, as the table gives them none.
- `Category` is one of: `High confidence of increase (or more)`, `Medium confidence of increase (or more)`, `Low confidence in direction of change`, `Medium confidence of decrease`, `High confidence of decrease`, `Not broadly relevant`.
- `ar6_code` is empty for 5 regions without an outline in `ar6_regions.geojson`.

## Sharing restriction

A map or merged table built from the IPCC file is likely adapted material, which CC BY-NC-ND 4.0 allows you to make but not to share. So outputs stay local (`outputs/` is gitignored) and none are committed or shown in the README, unless the IPCC gives written permission (copyright@ipcc.ch). This is our reading, not legal advice.

## Checklist

### E1. Data and disclaimers

- [x] Check the transcription against the PDF: all 1,602 category cells match (2026-12-16). Cells were classified by fill colour; region and driver names were also found in the PDF text
- [x] Split into the three files above
- [x] Licence notice, disclaimer and citation
- [x] README: data licences and the scope of the MIT licence

### E2. Loader

- [x] Read and validate the three files, with tests

Module `hazard_digest/sources/ar6_cid.py`, tests in `tests/test_ar6_cid.py`.

`load_ar6_cid(data_dir="data/assets")` returns a frozen dataclass of three DataFrames: `table`, `region_codes` and `taxonomy`.

- The loader does not merge the files, which keeps the IPCC content separate from ours. Users of the data join what they need.
- Each frame keeps its file's columns, row order and text. All values are strings, and empty cells are `""`, not `NaN`. Cells listing several hazards (`Heat wave; Heat stress`) are not split.
- The default path is relative to the working directory, like `hazard_digest.toml`, because the data is not part of the package.

A missing file raises `FileNotFoundError`. Each of these raises `ValueError`, naming the file and the offending values:

- columns differ from those under "Files";
- an unknown `Category`;
- an empty cell, other than `CID type`, `ar6_code`, `eu_taxonomy_hazard` and `eu_hazard_group`;
- a repeated `(Region, Climatic impact-driver)`, `region`, `climatic_impact_driver` or non-empty `ar6_code`;
- a region or driver name in one file that is missing from the file it matches;
- a region whose `CID type` is only partly empty, or that lacks a driver of its kind (land or ocean, told apart by the empty `CID type`);
- an `ar6_code` that is not in `ar6_regions.toml`.

Row counts are checked by a test on the committed files, not by the loader.

### E3. Map layers and AR6 maps

Design under "Maps" below.

- [x] `Layer` object, one adapter per source, and a renderer that knows no source; ThinkHazard! maps look as before (pixel-identical on 10 maps)
- [x] `reference/ar6_hazards.toml`, and `ar6` as a source of `hazards` and `regions`
- [x] AR6 adapter and `plot --source ar6`, with local output only (see "Sharing restriction")
- [x] Ocean regions plottable for AR6 only
- [x] Render and inspect by hand; check the colours with the `dataviz` skill
- [x] README

Code: `layers.py` (`Layer`, `LegendEntry`, `Adapter`), `sources/adapters.py` (the dictionary), `sources/thinkhazard_layers.py`, `sources/ar6_layers.py`, tests in `tests/test_ar6_layers.py`.

### E4. Side-by-side comparison

Design under "Comparison" below. Needs E3.

- [x] `reference/hazard_matches.toml`
- [x] `compare` command drawing two panels
- [x] Render and inspect by hand
- [x] README

Code: `plotting.py` (`plot_comparison`, `plot_comparisons`), `vocabulary.hazard_matches`, `_compare` in `cli.py`, tests in `tests/test_compare.py`.

Open issues, to revisit:

- ADM1 outlines are dense on the AR6 panel (globe, Europe) and darken the colours where divisions are small. A thinner line (about 0.08 pt instead of 0.15) would help.
- With `ar6` first, the AR6 panel shows region shapes but no land, as there is no coastline layer. It is harder to read than the reverse order, especially for Africa. Taken up in E5.

### E5. Coastlines for AR6 maps

Design under "Coastlines" below. Needs E4. Code: `Layer.land`, `regions.land_polygons`, `_draw_map` in `plotting.py`; tests in `tests/test_compare.py` and `tests/test_ar6_layers.py`. Closes the "no coastline layer" issue above.

- [x] Vendor Natural Earth 50m land in `reference/`, with a `NOTICE.md` entry (version, URL, SHA-256, public domain)
- [x] Land layer drawn on AR6 panels: pale land fill under the region colours, coastline edge over them
- [x] Ocean-only drivers: land is no longer "Not assessed" grey, and a note says land is not assessed; update the AR6 layer decision and the tests
- [x] `compare --outlines <source>`: draw that source's unit outlines on both panels (default: the first source's, as now)
- [x] Check Antarctica, the antimeridian and polar views by hand
- [x] Render and inspect `ar6` alone and `compare ar6 thinkhazard` with each `--outlines` choice
- [x] README

## Maps

### Views and data units

A region (globe, continent or AR6 region) sets only the view, as in [stage D](stage-d-data-visualization.md). Each source is coloured at its own data unit: ADM1 divisions for ThinkHazard!, AR6 reference regions for AR6. Nothing is aggregated to, or repainted on, another source's units.

### Layers

Each source has an adapter that loads its data and returns one `Layer` per hazard:

```python
@dataclass(frozen=True)
class Layer:
    source: str                      # "thinkhazard", "ar6"
    hazard: str                      # the source's own code: "FL", "river-flood"
    frame: GeoDataFrame              # shape and category per data unit, in draw order
    legend: tuple[LegendEntry, ...]  # category, label, colour, in legend order
    title: str                       # e.g. "River flood hazard level"
    legend_title: str                # e.g. "Hazard level"
    notes: tuple[str, ...]           # attribution, scenario period, disclaimer
    version: str | None              # snapshot id; None for AR6
    curved_outline: bool             # densify the region outline to match the unit edges
```

- A `LegendEntry` may carry a hatch.
- An adapter also declares its hazard codes and whether it covers ocean regions. Adapters are registered in a plain dictionary by source name.
- The renderer draws a layer on a panel, optionally with the unit outlines of another layer. `plot_hazard` and `plot_hazards` change signature to suit.
- Output is `outputs/<source>/[<version>/]<region>/<hazard>.png`, so ThinkHazard! paths do not change.

### AR6 layer

The adapter joins the table to the region outlines in memory. The loader and the committed files do not change. `reference/ar6_hazards.toml` pairs a short code (`river-flood`, `fire-weather`) with each of the table's driver names.

| Topic | Decision |
|---|---|
| Colours | Purple for decrease and orange for increase, darker for high confidence. Not red and green, as an increase is not always bad |
| Low confidence in direction | Pale neutral |
| Not broadly relevant | White with hatching, unlike "no data" (grey) |
| Legend wording | The table's own category names |
| Ocean regions | Drivers found only for ocean regions colour the oceans. "Marine heatwave", given for both, colours land and ocean |
| Regions without a value | On a map of an ocean-only driver, land is shown by the coastline layer (E5), not by grey regions, and a note says land is not assessed. On a map of a land-only driver, ocean regions are left as sea |
| Five regions without outlines | Left out, with a note on the map. No shapes are made up |
| Notes on every map | "Projected change, mid-21st century", the scenarios, the IPCC citation, the outline attribution (CC BY 4.0), and "CC BY-NC-ND 4.0, local use only, do not share" |
| Default run | `plot --source ar6` without `--hazard` draws every driver for the globe |

### CLI

`plot --source` picks the source and defaults to `thinkhazard`:

```bash
hazard-digest plot --source ar6 --hazard river-flood --region africa
```

## Coastlines

| Topic | Decision |
|---|---|
| Source | Natural Earth 50m land polygons, vendored in `reference/` like the AR6 outlines. Public domain; the notice still credits Natural Earth. Nothing is downloaded at run time |
| Resolution | One only (50m), for every view. A second resolution can be added if global maps prove too slow |
| Scope | Land polygons only. Country borders are out of scope |
| Where | On AR6 panels, whether the map stands alone or is the AR6 side of a comparison. ThinkHazard! panels are unchanged, as their ADM1 fills already show the land |
| Drawing | Pale land fill below the region colours, and the land edge as a thin line above them. The AR6 regions are not clipped to the land |
| Ocean-only drivers | Land shows through as the pale fill, so land regions need no "Not assessed" grey or legend entry. A note says "Land is not assessed for this driver (ocean regions only)" |

### Outlines in comparison

By default `compare` draws the first source's unit outlines on both panels (see below). `--outlines <source>` picks the source instead, so `compare ar6 thinkhazard --outlines thinkhazard` draws the ThinkHazard! ADM1 lines over the AR6 panel as well. Both panels then show the same boundaries, including the fine division lines over land, which is the point of the option.

- The source named must be one of the two. Its snapshot must exist, as for the panel itself.
- The chosen source's outlines are drawn once on each panel, including its own.
- The Natural Earth coastline stays on the AR6 panel in every case.
- The thin line width of ADM1 outlines is unchanged (`Layer.outline_width`).

## Comparison

```bash
hazard-digest compare ar6 thinkhazard --hazard river-flood --region africa
```

`compare` takes exactly two different sources and draws one panel for each, side by side in the order given, over the same view. The first source takes precedence:

- Its data unit outlines are drawn on both panels (lines only; colours are unaffected). ADM1 lines need to be very thin.
- `--hazard` takes its hazard codes. Without it, every hazard with a match is drawn and the others are logged as skipped.

Each panel keeps its own title, legend and notes; the second also says whose outlines it shows. Output is `outputs/compare/<first>-vs-<second>/<snapshot>/<region>/<hazard>.png`, where `<hazard>` is the first source's code and `<snapshot>` the ThinkHazard! snapshot id, so that a newer snapshot does not overwrite older images. A region must have data in both sources, so ocean regions are rejected.

### Hazard matches

`reference/hazard_matches.toml` is our own list, with one entry per hazard concept and the codes of each source, the default first. The alternates in the third column below are reachable only with `ar6` as the first source. It does not use `cid_eu_taxonomy.csv`, which is unreviewed and too coarse for drought.

| ThinkHazard! | AR6 default | AR6 also accepted |
|---|---|---|
| `FL` River flood | River flood | |
| `UF` Urban flood | Heavy precipitation and pluvial flood | |
| `CF` Coastal flood | Coastal flood | |
| `LS` Landslide | Landslide | |
| `CY` Cyclone | Tropical cyclone | |
| `DG` Water scarcity | Hydrological drought | Aridity, Agricultural and ecological drought |
| `EH` Extreme heat | Extreme heat | |
| `WF` Wildfire | Fire weather | |
| `EQ`, `TS`, `VA` | none | |

A hazard without a match in the second source stops `compare` with a message. The matches come from the hazard names and have not been checked against ThinkHazard!'s definitions.
