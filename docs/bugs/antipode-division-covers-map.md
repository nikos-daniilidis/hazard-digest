# A division over the antipode covers the whole map

Status: fixed. Found 2026-12-16, snapshot `20261215T074943Z`.

## Symptom

`hazard-digest plot --region ar6:SEA` produces maps in which everything, including the sea, is filled with one colour. In `CF.png` the whole map is red. Land that should have another level, or no data, is hidden.

A black outline also surrounds the region. That is **not** part of this bug: it is the AR6 region outline, drawn on purpose (see [stage D](../specifications/stage-d-data-visualization.md), decision "AR6 view and outline").

## Cause

Regional maps use a Lambert azimuthal equal-area projection centred on the region. The antipode of the centre, the point on the opposite side of the globe, is smeared into a circle around the whole world. A division that contains the antipode is therefore turned inside out when projected: it fills everything except itself.

For SEA the centre is 124°E, 4.75°N, so the antipode is 56°W, 4.75°S, in Pará (Brazil). Pará is drawn late in `draw_order`, so it paints over the sea and most of the land. In longitude and latitude no division covers the open sea, so the data and the processing step are not at fault.

The existing longitude window clips divisions at the seam meridian only. It does not remove the antipode.

## Affected regions

A check of every default view found a division of the snapshot at the antipode for `ar6:EAS`, `ar6:NEAF`, `ar6:NWS`, `ar6:SEA`, `ar6:SSA` and `ar6:SWS`. The broken render was seen for SEA; the others follow from the same geometry. All hazard types are affected, since they share boundaries. The colour depends on that division's level.

## Fix

Cut a small box around the antipode out of the drawing copy before projecting. That place is never visible on a regional map, and stored and processed data do not change.

A pale blue sea is added at the same time, to tell water from land. It is not by itself a fix: the inverted division would be drawn on top of it.

## Not covered

Other azimuthal projections passed with `--projection` (for example azimuthal equidistant or stereographic) have the same weakness. Only Lambert azimuthal equal-area is handled.

## Verification

- `tests/test_plotting.py` covers a division over the antipode, for a mid-latitude and a polar view, and the sea fill.
- `CF` was rendered for all 54 regions and looked at; no map is covered by a single division.

## Seen while verifying, separate: straight edges in Greenland

`ar6:GIC` and `ar6:NEN` show straight-edged wedges across Greenland. Checked 2026-12-16: the edges come from the ThinkHazard! boundaries. Neither the repair step nor the download introduces them.

- `https://www.thinkhazard.org/en/report/98.geojson`, fetched that day, has the same straight edges. After reprojection and 6-decimal rounding, all three divisions match snapshot `20261215T074943Z` to within 1e-6 degrees.
- `Vestgronland`, `Ostgronland` and `Nordgronland` are already invalid (self-intersection) in the source, before reprojection.
- `make_valid` changes no area and moves no vertex (to floating-point precision). It only changes the number of polygon parts.
- The three divisions do not overlap. The straight edges are the borders between them, running inland across Greenland, so neighbours with different levels look like wedges.

Nothing to fix in this tool: the maps show the boundaries as published.
