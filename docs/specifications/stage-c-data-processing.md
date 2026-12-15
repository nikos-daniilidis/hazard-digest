# Stage C: Data Processing

Implementation plan for group C of [hazard-digest-mvp-plan.md](hazard-digest-mvp-plan.md). The MVP plan says what to build; this document says how.

## Scope

Stage C takes a loaded snapshot ([stage B](stage-b-data-storage.md)) and returns, for each hazard type, a GeoDataFrame ready for plotting: levels joined to repaired boundaries, levels as an ordered categorical, and a drawing order. It runs in memory on every call; nothing is saved.

Out of scope: plotting (stage D), a CLI command, saving processed output, reprojection for display, simplifying geometry, and ADM2.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Output shape | `dict[str, GeoDataFrame]`, one frame per hazard type | `draw_order` depends on which divisions are `no-data` for that type. Geometry is repaired once and shared |
| Join key | `(country_code, division_code)`; both sides checked for uniqueness | `division_code` alone is unique in the current snapshot (3,442 rows), but the key stays the same as in stage B |
| Overlaps | Not edited; drawn in a defined order | See the MVP plan decisions for C |
| Area for ordering | Computed in EPSG:6933 on a temporary copy | Degrees area is wrong at high latitudes. Stored geometry stays EPSG:4326 |
| Unmatched rows | Inner join per hazard type; dropped codes are logged and reported, on both sides | Zero today; guards future snapshots |
| Antarctica | Exempt from the antimeridian split by `country_name == "Antarctica"`, a named constant | Its polygon encloses the pole. Stage D checks how it renders |
| Reporting | `ProcessingReport` dataclass plus `logging` warnings | Tests need no log capture and D can print it |
| Interface | Library function only | Output is recomputed on each run, so there is nothing to show from a command |

## Input

`ThinkHazardData` as returned by `load_thinkhazard()`: `hazards` (one table per type, columns `division_code, division_name, country_code, country_name, hazard_level`, all strings), `boundaries` (GeoDataFrame, EPSG:4326, same four columns plus `geometry`) and `source_info`.

## Steps

1. **Validate input.** The key `(country_code, division_code)` must be unique in `boundaries` and in each hazard table, and the CRS must be EPSG:4326; otherwise raise.
2. **Repair geometry (once).** Null geometry stays null. Invalid geometry goes through `shapely.make_valid`; if the result is a `GeometryCollection`, keep only its polygonal parts (a `Polygon` or `MultiPolygon`); if none remain, the geometry becomes null. Count the repaired geometries. The input frame is not modified.
3. **Split at the antimeridian (once).** A division is flagged when the longitude span of its (repaired) bounds is greater than 180 degrees and its `country_name` is not `ANTIMERIDIAN_EXEMPT` (`"Antarctica"`). For each flagged geometry:
   1. shift every longitude below 0 by +360;
   2. `make_valid` the result;
   3. intersect with the box lon 0 to 180 and the box lon 180 to 360;
   4. shift the second part back by -360, keep only polygonal parts (a cut along an edge can leave lines or points), and combine both into one `MultiPolygon`.

   Record the codes split. Exempt divisions that exceed the span are recorded as `antimeridian_exempt`.
4. **Compute area (once).** Reproject a copy to EPSG:6933 and take `geometry.area`. Null geometry gets area 0.
5. **Per hazard type**, from `data.hazards`:
   1. inner-join the boundaries to the levels on `(country_code, division_code)`; names and codes come from the boundaries, so the two sides cannot disagree;
   2. rows on either side without a match are dropped; log one warning per hazard type with the count and codes, and record them in the report;
   3. add `level`: an ordered `pandas.Categorical` with categories `["VLO", "LOW", "MED", "HIG"]`, where `no-data` becomes missing; any other value raises with the value and the division;
   4. add `draw_order`: the 0-based position when sorting by (missing `level` first, area descending, `division_code` as a string); divisions drawn later are drawn on top;
   5. return the frame sorted by `draw_order`, with columns `division_code, division_name, country_code, country_name, hazard_level, level, area, draw_order, geometry`.

Stage D plots rows in frame order. The original `hazard_level` string stays beside `level`, so nothing is lost.

## Types

```python
LEVELS = ("VLO", "LOW", "MED", "HIG")
ANTIMERIDIAN_EXEMPT = "Antarctica"

@dataclass(frozen=True)
class ProcessingReport:
    repaired_geometries: int
    antimeridian_split: tuple[str, ...]      # division codes
    antimeridian_exempt: tuple[str, ...]     # division codes
    dropped_boundaries: dict[str, tuple[str, ...]]  # hazard type -> codes with no level row
    dropped_levels: dict[str, tuple[str, ...]]      # hazard type -> codes with no boundary

@dataclass(frozen=True)
class ProcessedData:
    hazards: dict[str, geopandas.GeoDataFrame]
    report: ProcessingReport
    source_info: dict[str, Any]              # passed through from the input
```

## Module layout

```
src/hazard_digest/
  processing.py                 # all of stage C
tests/
  test_processing.py
```

One module, because only ThinkHazard! data is processed so far. If a second source arrives, the generic parts (repair, split, order) move out then.

## Function overview

| Function | Does |
|---|---|
| `process_thinkhazard(data) -> ProcessedData` | The steps above |
| `repair_geometry(boundaries) -> tuple[GeoDataFrame, int]` | Step 2 |
| `split_antimeridian(boundaries) -> tuple[GeoDataFrame, list[str], list[str]]` | Step 3: frame, codes split, codes exempt |
| `split_geometry(geometry) -> BaseGeometry` | Splits one geometry |
| `add_area(boundaries) -> GeoDataFrame` | Step 4 |
| `join_hazard(boundaries, levels) -> tuple[GeoDataFrame, list[str], list[str]]` | Step 5.1 and 5.2 |
| `order_levels(frame) -> GeoDataFrame` | Steps 5.3 to 5.5 |

## Tests

Offline, on small synthetic frames; one test on the stored snapshot is marked to skip when `data/thinkhazard/` is empty.

| Test | Checks |
|---|---|
| Repair | A bow-tie polygon becomes valid; a `GeometryCollection` result keeps only polygons; valid and null geometry unchanged; count is right; input frame unmodified |
| Split | Polygonal parts only (no slivers); a polygon spanning 170 to -170 becomes a `MultiPolygon` with no part wider than 180 degrees, area preserved within tolerance; a division in a normal position is untouched |
| Split exempt | A division with `country_name` `Antarctica` and a span over 180 is not split and is listed in `antimeridian_exempt` |
| Join | Matching rows join; names come from the boundaries; an extra row on either side is dropped and reported with its codes |
| Join key | Same `division_code` in two countries joins correctly; a duplicated key raises |
| Levels | Categorical is ordered `VLO < LOW < MED < HIG`; `no-data` is missing; an unknown value raises |
| Draw order | `no-data` first, then larger area first, ties by division code; overlapping synthetic regions: the smaller, data-bearing one is last |
| Area | A region of the same degree width has a larger area near the equator than near 70 degrees latitude |
| Input checks | Wrong CRS raises; stored boundaries are not changed |
| Report | Counts and codes in `ProcessingReport` match the logged warnings (`caplog`) |
| Real snapshot | 11 frames of 3,442 rows each; 284 repaired; the 6 flagged divisions give 5 split and 1 exempt; no missing geometry; every frame is sorted by `draw_order` |

## Project setup

- `shapely` is already installed with geopandas; add `shapely >= 2.0` to the `pyproject.toml` dependencies since the module imports it directly. No other new dependencies.
- `README.md`: a short section on `process_thinkhazard`.

## Done when

- The functions above exist, and offline tests and mypy pass.
- The findings are recorded here: repaired count, divisions split and exempt, and time taken for the full snapshot.
- Group C checkboxes are updated in the MVP plan, including the "check that every hazard row has a boundary" finding.

## Findings

Full snapshot `20261215T074943Z`, run on 2026-12-15:

- 11 frames of 3,442 rows each; no missing geometry; no unmatched codes on either side (every hazard row has a boundary and the reverse). Hazard levels seen: `VLO`, `LOW`, `MED`, `HIG`, `no-data`.
- 284 geometries repaired.
- 6 divisions exceed the 180 degree span: 5 split (`1739` Kiribati, `2501` Chukotskiy Okrug, `3215` Alaska, `40188` and `40189` Fiji), 1 exempt (`426` Antarctica). All five split divisions genuinely cross the antimeridian, so there were no false positives. Area is preserved (Alaska 277.62 to 277.58 square degrees, from the repaired cut).
- `process_thinkhazard` takes about 0.6 s for the full snapshot, excluding loading.
- `ProcessingReport.dropped_boundaries` and `dropped_levels` list only hazard types that had drops, so they are empty dicts today.

## Handoff to stage D

- Call `process_thinkhazard(load_thinkhazard())` and plot each frame in row order, with the frame's `level` for colour and `NaN` as "no data".
- `source_info["snapshot_id"]` is the snapshot to annotate on the plot.
- Check the Antarctica rendering. If its polygon draws badly, the fix belongs in D (for example by clipping the map extent) or in a later change to this stage.
