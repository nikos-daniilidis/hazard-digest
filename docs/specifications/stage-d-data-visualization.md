# Stage D: Data Visualization

Implementation plan for group D of [hazard-digest-mvp-plan.md](hazard-digest-mvp-plan.md). The MVP plan says what to build; this document says how.

## Scope

Stage D takes the output of [stage C](stage-c-data-processing.md) (`ProcessedData`) and writes one static PNG choropleth per hazard type and region. A region is the whole globe, one of 7 continents, or one of the IPCC AR6 WGI reference regions. It adds a `plot` command and a `regions` command to the CLI.

Out of scope: interactive output, cartopy, ADM2, changing or clipping the stored or processed data, hiding or dimming divisions outside the region (see the MVP plan's follow-up work), ocean regions, and comparing snapshots.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Region selection | Crop the view; never filter or cut the data. All divisions are drawn, the map extent is set from the region | Divisions do not follow AR6 or continent outlines. Cropping invents no geometry and drops nothing |
| Vocabularies | Hazard types, hazard levels, continents and AR6 regions are each listed explicitly in a static TOML file under `src/hazard_digest/reference/`; code reads them and does not repeat them. See "Vocabularies" | One reviewable source for codes and display names. Today the hazard codes are in `config.py`, the levels in `processing.py`, and the names would be a third copy in `plotting.py` |
| Region ids | `globe`; `africa`, `antarctica`, `asia`, `europe`, `north-america`, `oceania`, `south-america`; `ar6:<ACRONYM>` (e.g. `ar6:SAH`) | One string works for the library, the CLI and file names |
| Continents | A hand-defined view box per continent (lon/lat), in a TOML file | Since selection is a crop, no polygon is needed. Europe/Asia limits are arbitrary anyway. A box may run past 180 degrees east (Oceania) |
| AR6 regions | Vendored `IPCC-WGI-reference-regions-v4.geojson` (58 regions). 46 are plottable: type `Land` or `Land-Ocean`. The 12 `Ocean` regions are rejected with a clear error | Ocean regions have no ThinkHazard! data |
| AR6 view and outline | The view is the region polygon's projected bounds plus a margin. The polygon is drawn as an outline on top | Shows where the region is, and divisions that straddle its edge stay whole |
| Projection | `globe`: Robinson. Every other region: Lambert azimuthal equal-area centred on the region. Overridable with a `projection` argument. Reprojection happens only inside the plotting function; stage C data stays in EPSG:4326 | Equal-area keeps sizes honest in a choropleth. Centred projections avoid stretching at high latitude. No cartopy needed |
| Colour | One sequential 4-class palette for `VLO` to `HIG` (ColorBrewer YlOrRd, 4 classes); light grey for `no data` | Levels are ordered, so colour must be too. Checked with the `dataviz` skill during implementation |
| Drawing | Rows are drawn in the frame's `draw_order`, with explicit per-row colours | Keeps stage C's overlap handling. Avoids geopandas' categorical legend and missing-value quirks |
| Interface | Library function plus `hazard-digest plot` and `hazard-digest regions` | `plot` has options and writes files, so a command is useful here, unlike in stage C |
| Output | `outputs/thinkhazard/<snapshot_id>/<region-slug>/<TYPE>.png`; `out_dir` is the source-level root and defaults to `outputs/thinkhazard`; `outputs/` is already gitignored | Plots are tied to the snapshot they came from; re-running overwrites |
| Defaults | Region `globe`, all 11 hazard types, latest full-scope snapshot | A bare `hazard-digest plot` does something sensible |

## Vocabularies

Static files in `src/hazard_digest/reference/`, read with `importlib.resources`. Filling them in is implementation work; this section fixes where they live and what they hold.

| File | Holds | Read by |
|---|---|---|
| `thinkhazard_hazards.toml` | `[hazard.<CODE>]` for the 11 types, in the order they are listed in the config today, each with `name` (display name, e.g. "River flood"); `[level.<CODE>]` for `VLO`, `LOW`, `MED`, `HIG` in order, each with `name` ("Very low", ...), and the `no-data` code with its label ("No data") | `config.HAZARD_TYPES`, `processing.LEVELS` and the plot legend and titles |
| `ar6_regions.toml` | `[region.<ACRONYM>]` for all 58 AR6 regions: `name` (display name, e.g. "Sahara"), `type` (`Land`, `Land-Ocean` or `Ocean`). Plottable means type is not `Ocean` | The region registry |
| `continents.toml` | `[continent.<id>]` for the 7 continents: `name` and the view box | The region registry |
| `ar6_regions.geojson` | AR6 geometry only | `fit_view`, the outline |

Rules:

- The TOML files are the source of the vocabulary; geometry and CSVs are checked against them, not the other way round.
- `config.HAZARD_TYPES` and `processing.LEVELS` become values read from `thinkhazard_hazards.toml`. This is a small change to stages A and C code, with no change in behaviour; their existing tests must still pass.
- Region ids are built from the files: `ar6:<ACRONYM>` and the continent table keys. The registry never derives names from the GeoJSON `Name` field.
- Each file begins with a comment saying where its values came from. `NOTICE.md` covers the AR6 files.

## Regions

### Region model

```python
@dataclass(frozen=True)
class Region:
    id: str                    # "globe", "africa", "ar6:SAH"
    name: str                  # "Africa", "Sahara"
    kind: str                  # "globe" | "continent" | "ar6"
    view: BaseGeometry         # EPSG:4326 geometry the view is fitted to
    outline: BaseGeometry | None   # drawn on top; AR6 regions only
    attribution: str | None    # AR6 regions: citation text required by CC BY 4.0
```

`view` is a rectangle polygon for the globe and continents, and the region polygon for AR6. For a continent whose box passes 180 degrees east, `view` is built in shifted longitudes (up to 360); this is why it is a geometry rather than four numbers.

### Registry

`get_region(region_id) -> Region` and `list_regions() -> list[Region]` (globe, then continents, then AR6 by acronym). Matching is case-insensitive; `ar6:sah` works. An unknown id raises `ValueError` listing close matches. An AR6 `Ocean` region raises `ValueError` saying that ocean regions have no ThinkHazard! data.

### Continent view boxes

In `src/hazard_digest/reference/continents.toml`, each entry `[continent.<id>]` with `name`, `lon_min`, `lat_min`, `lon_max`, `lat_max`. Starting values, to be tuned by eye during implementation and then recorded under Findings:

| id | lon_min | lat_min | lon_max | lat_max | Note |
|---|---|---|---|---|---|
| `north-america` | -168 | 7 | -12 | 84 | includes Central America, the Caribbean and Greenland |
| `south-america` | -82 | -56 | -34 | 13 | |
| `africa` | -26 | -36 | 64 | 38 | includes Cabo Verde and the Indian Ocean islands |
| `europe` | -25 | 34 | 45 | 72 | Russia is cut at about the Urals; Svalbard is out of view |
| `asia` | 25 | -11 | 180 | 78 | includes Indonesia and the Russian Far East |
| `oceania` | 110 | -48 | 190 | 10 | 190 means 170 degrees west, so Fiji and Kiribati stay in view |
| `antarctica` | -180 | -90 | 180 | -62 | uses the polar rule below |

### AR6 data

`src/hazard_digest/reference/ar6_regions.geojson`: a verbatim copy of `IPCC-WG1/Atlas`, `reference-regions/IPCC-WGI-reference-regions-v4.geojson` (EPSG:4326; columns `id`, `Continent`, `Type`, `Name`, `Acronym`; 58 rows, 696 KB). It is committed because the repository ships it as package data. `src/hazard_digest/reference/NOTICE.md` records the source URL, the commit it was copied from, the SHA-256 of the file, the licence (CC BY 4.0, Iturbide et al. 2022) and the required citation.

Two regions touch both ±180 degrees: `RAR` (Russian Arctic, a 2-part `MultiPolygon`) and `EAN` (E. Antarctica); their bounds span 360 degrees. They use the polar rule below.

Display names come from `ar6_regions.toml`, not from the GeoJSON `Name` field. The acronym is always shown too (title: `Sahara (SAH)`).

## Projection and view

`fit_view(region, projection=None) -> View` where `View` holds the CRS, the projected extent `(xmin, ymin, xmax, ymax)` and a longitude window (`None` for the default globe).

1. **Projection.** `globe`: `+proj=robin +lon_0=0`. Otherwise Lambert azimuthal equal-area (`+proj=laea +lat_0=… +lon_0=…`) with:
   - `mid_lat`, `mid_lon`: the centre of the `view` bounds (in shifted longitudes);
   - **polar rule:** if `|mid_lat| >= 60`, `lat_0` is ±90, else `lat_0 = mid_lat`;
   - `lon_0 = mid_lon` if the longitude span is at most 180 degrees, else 0 (`RAR`, `EAN`, Antarctica).

   `projection` (any CRS that `pyproj.CRS.from_user_input` accepts) replaces this.
2. **Extent.** Densify the `view` boundary (one vertex per 0.5 degree), project it, take its bounds, and pad each side by 5% (globe: 2%). The axes get this extent and `aspect="equal"`. Figure size follows the extent's aspect ratio: 10 in wide for regions, 12 in wide for the globe, 150 dpi by default.
3. **Longitude window.** The window is the 360 degrees that end at the projection's seam: `(lon_0 - 180, lon_0 + 180)`, with `lon_0` the central meridian of the CRS (0 when the CRS does not say). It is `None` for the default globe. An earlier draft widened the view bounds by 10%; that cut divisions at meridians still inside the rectangular map extent (a lat/lon box projects to a shape narrower than its bounding rectangle), leaving visible straight or curved cut edges on `europe` and `asia`.
4. **Select and clip for drawing.** For each division, shift its longitudes by -360, 0 and +360; keep the copies that intersect the window; intersect each with the window box. The box is taken 1e-6 degrees inside the window, because a vertex exactly on the seam can be projected to either side of the map. This is for drawing only; it is applied to a copy and never saved. It matters because a division that straddles the seam (e.g. Greenland or Iceland for an `oceania` map centred on 150 degrees east) would otherwise be drawn as a smear across the map. All divisions are kept, so nothing visible is lost; for `oceania` a division at -175 is drawn at 185. For the default globe the seam is at ±180 degrees, where stage C already split divisions, so the step is skipped.
5. **Antipode.** A Lambert azimuthal projection smears the antipode of its centre into a circle around the world, so a polygon covering it is turned inside out and fills the map. For these views, a box of 5 degrees either side of the antipode is left out of the clip area of step 4 (a band across the window when it reaches a pole). See [the bug report](../bugs/antipode-division-covers-map.md).

The projected `view` is the only thing that sets the extent; the data does not.

## Drawing

For `plot_hazard(frame, hazard_type, region, snapshot_id, …)`:

1. Select and clip (above), reproject the frame to the view CRS, keep the row order (`draw_order`).
2. Colours: `level` maps to the palette; missing `level` maps to the `no data` grey. One colour list, one call to `GeoSeries.plot(color=colours, edgecolor=…, linewidth=…)`. Edge lines are thin and a slightly darker shade of the face, so small divisions stay visible but borders do not dominate; the globe uses a thinner line than a region. Details are tuned by eye.
3. Sea: a pale blue fill under the divisions, covering the map (the globe: the outline of the world).
4. AR6 regions: draw `outline` on top (projected, black, 1.2 pt, no fill).
5. Legend: five patches in the order of the levels in `thinkhazard_hazards.toml` (`Very low`, `Low`, `Medium`, `High`, then `No data`), titled `Hazard level`. Placed in an empty corner or below the map, so it never covers data.
6. Title: `<hazard name> hazard level: <region name>`, e.g. `River flood hazard level: Sahara (SAH)`. Hazard names come from `thinkhazard_hazards.toml`. Starting values, to be checked against the ThinkHazard! site: `FL` River flood, `UF` Urban flood, `CF` Coastal flood, `EQ` Earthquake, `LS` Landslide, `TS` Tsunami, `VA` Volcano, `CY` Cyclone, `DG` Water scarcity, `EH` Extreme heat, `WF` Wildfire.
7. Annotation (small text under the map): `Source: ThinkHazard! (GFDRR), ADM1 hazard levels · snapshot <snapshot_id>`; for AR6 regions, a second line with the `Region.attribution` text. No axes, ticks or frame.
8. Save as PNG, `bbox_inches="tight"`, white background; close the figure after saving so a long run does not hold figures in memory.

## Types and functions

```python
def plot_hazards(
    processed: ProcessedData,
    regions: Iterable[str] = ("globe",),
    hazard_types: Iterable[str] | None = None,   # None: all in `processed`
    out_dir: Path = Path("outputs/thinkhazard"),
    projection: str | None = None,
    dpi: int = 150,
) -> list[Path]: ...
```

`plot_hazards` takes the snapshot id from `processed.source_info["snapshot_id"]`, validates region ids and hazard types before drawing anything, and returns the files written.

| Function | Module | Does |
|---|---|---|
| `get_region(region_id) -> Region`, `list_regions() -> list[Region]` | `regions.py` | The registry |
| `fit_view(region, projection=None) -> View` | `regions.py` | Projection, extent, longitude window |
| `select_for_view(frame, view) -> GeoDataFrame` | `plotting.py` | Step 4 of the projection section |
| `plot_hazard(frame, hazard_type, region, snapshot_id, view, dpi) -> Figure` | `plotting.py` | One map |
| `plot_hazards(...)` | `plotting.py` | All combinations; saves the files |
| `output_path(out_dir, snapshot_id, region, hazard_type) -> Path` | `plotting.py` | `ar6:SAH` becomes `ar6-sah` in the directory name |

## CLI

```bash
.venv/bin/hazard-digest plot                                  # globe, all 11 hazards, latest snapshot
.venv/bin/hazard-digest plot --region africa --hazard FL EQ   # repeat --region for more regions
.venv/bin/hazard-digest plot --region ar6:SAH --snapshot 20261215T074943Z --out ./outputs/thinkhazard --dpi 200
.venv/bin/hazard-digest plot --region africa --projection EPSG:6933
.venv/bin/hazard-digest regions                               # id, name, kind, one per line
```

`plot` loads the snapshot (`load_thinkhazard`), runs `process_thinkhazard`, logs the processing report's repaired and dropped counts, plots, and prints each file written. A missing snapshot or an unknown region or hazard prints a short message to stderr and returns 1, like `fetch` does.

## Module layout

```
src/hazard_digest/
  vocabulary.py                   # loads hazards.toml; config and processing read it
  regions.py                      # Region, registry, fit_view
  plotting.py                     # palette, hazard names, drawing, plot_hazards
  reference/
    thinkhazard_hazards.toml      # hazard types and levels, with display names
    ar6_regions.toml              # AR6 acronyms, display names, types
    continents.toml               # continent names and view boxes
    ar6_regions.geojson           # vendored geometry, see NOTICE.md
    NOTICE.md
  cli.py                          # + plot, regions
tests/
  test_regions.py
  test_plotting.py
  test_cli.py                     # + plot and regions
```

## Tests

Offline, on small synthetic frames and the vendored files. Maps are drawn with `matplotlib.figure.Figure` directly, not `pyplot`, so no backend setting is needed and no figure is ever registered globally. One test on the stored snapshot is marked to skip when `data/thinkhazard/` is empty.

| Test | Checks |
|---|---|
| Registry | `globe`, 7 continents and 46 AR6 regions are listed; ids are unique; case-insensitive lookup; unknown id error suggests matches; `ar6:SOO` (ocean) raises with the ocean message |
| AR6 file | 58 rows, `Land`/`Land-Ocean` count is 46, every acronym is unique; the file matches the SHA-256 in `NOTICE.md` |
| Vocabularies | `ar6_regions.toml` acronyms equal the GeoJSON acronyms exactly, and the types agree; every region and hazard has a non-empty name; `thinkhazard_hazards.toml` has the 11 types and the 4 levels in order; `config.HAZARD_TYPES` and `processing.LEVELS` equal what the file lists; every `hazard_level` value in the stored CSVs is in the vocabulary (real-snapshot test) |
| Continents | All 7 entries exist in the TOML and are valid boxes; `oceania` has `lon_max > 180` |
| Projection rule | A mid-latitude region gets `lat_0` equal to its centre; one with `|mid_lat| >= 60` gets ±90; `RAR` and `EAN` get `lon_0 = 0`; an explicit `projection` wins |
| Extent | The projected extent contains the whole `view`; padding is applied; the globe extent is that of Robinson |
| Select and clip | Every division is kept; a division straddling the projection seam is clipped into two pieces, not smeared (tested with an equirectangular CRS, where sizes are easy to read); a division at -175 is shifted to 185 for an `oceania` view; row order is kept; the input frame is unmodified |
| Colours | `VLO` to `HIG` map to four distinct palette colours in order; missing `level` maps to grey |
| Draw order | The artists on the axes follow the frame's row order |
| Legend and text | Legend has five entries in order; the title holds the hazard name and region name; the annotation holds the snapshot id; an AR6 map also holds the attribution, and a continent map does not |
| Output | `plot_hazards` writes `<out>/<snapshot>/<region-slug>/<TYPE>.png`, valid PNGs of the expected pixel size; invalid region or hazard raises before any file is written; figures are closed afterwards |
| CLI | `regions` lists the registry; `plot` with a fake snapshot writes files; missing snapshot and unknown region return 1 |
| Real snapshot | `globe`, `africa`, `oceania`, `ar6:RAR` and `antarctica` render for one hazard type without error and the PNGs are not blank |

## Project setup

- `pyproject.toml`: package data for `hazard_digest/reference/*` (`[tool.setuptools.package-data]`); `pyproj` is installed with geopandas and imported directly, so add `pyproj >= 3.6` to the dependencies. No other new dependencies.
- `README.md`: a Visualization section with the commands above and the AR6 attribution.
- Read the reference files with `importlib.resources`, not relative paths, so an installed copy works.

## Done when

- The functions and commands above exist; offline tests and mypy pass.
- Rendered by hand and looked at (not only tested): all 11 hazards for `globe`; all 7 continents for one hazard; AR6 `SAH`, `CAR`, `NZ`, `RAR`, `EAN` and `GIC`. Fix what looks wrong.
- The findings are recorded below: final continent boxes, how Antarctica renders (the open question from stage C), whether any seam artefact remains, the time for 11 globe plots, and the PNG size.
- Group D checkboxes are updated in the MVP plan.

## Findings

Snapshot `20261215T074943Z`, river flood (`FL`) unless noted. All maps were rendered and inspected by hand: all 11 hazards on the globe, all 7 continents, and AR6 `SAH`, `CAR`, `NZ`, `RAR`, `EAN` and `GIC`.

- **Continent boxes.** Two changes from the starting values: `oceania` `lat_min` -50 to -48 (the bottom fifth of the map was empty), `antarctica` `lat_max` -60 to -62 (the peninsula tip is at about -63). The others are unchanged. Because a lat/lon box projects to a shape narrower than its bounding rectangle, each continent map also shows neighbouring land in the corners (e.g. Europe in the corners of `africa`); this follows the "crop the view" rule.
- **Antarctica** renders correctly as a band along the bottom of the Robinson globe, and as a full disc on its own map (polar Lambert, pole at the centre). It needed no clipping. It is a single `no-data` polygon for `FL`, and fills as one division for hazards that have data (`VA` high, `TS` medium). One thin vertical line is visible from the pole to the coast on `antarctica`, `ar6:EAN`: it is the polygon's own closing edge along the antimeridian, drawn by the edge line. It was left alone.
- **Seam artefacts.** None remain. Two defects were found while looking and fixed: the window rule of the first draft (see step 3 above), and vertices exactly on the seam, which projected to the wrong side.
- **Palette.** The 4-class YlOrRd ramp has monotone lightness. The skill's ordinal validator fails it on two points inherent in the chosen palette: a hue spread of 80 degrees, and the lightest class at 1.04:1 against white. Because of the second, `Very low` divisions are kept visible by their darker thin edge, and the legend patches carry the same edge. No data is `#d0d0d0`.
- **Slivers.** Thin white hairlines show between some large divisions (Brazil, Australia) at full size. They are gaps in the stored boundaries (coordinates are rounded when saved), not clipping; the globe edge width was raised from 0.12 to 0.2 to cover most of them.
- **Time.** 11 globe plots, including loading and processing the snapshot: 4.2 s. 14 maps (globe, 7 continents, 6 AR6 regions): about 6 s.
- **PNG size.** About 0.5 MB each for the globe at 150 dpi (1830 x 1120 px); 5.4 MB for all 11.


## Open points for the design checkpoint

- **Divisions outside an AR6 outline are drawn at full colour.** This follows the chosen "crop the view" rule, but on a small region (e.g. `NZ`) the neighbouring colours can read as part of the region. The outline mitigates this. Dimming the outside is listed under follow-up work.
- **Antarctica on the globe.** Resolved: it draws correctly; see Findings.
- **AR6 licence.** CC BY 4.0 requires attribution; the plots and `NOTICE.md` carry it. The Atlas repository's code is Apache-2.0, but only the data file is used.
- **Hazard and AR6 display names** in the vocabulary files are starting values and still must be checked: hazard names against the ThinkHazard! site (not done offline), AR6 names against the Atlas (written out from the Atlas full names, not compared by machine). The citation DOI in `NOTICE.md` and the README was written from memory and should be confirmed.
