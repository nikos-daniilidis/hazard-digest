# Hazard Digest

Tools to download, open, postprocess, save, and visualize natural hazard data.

## Architecture

This package consists of the following components:

### Data download

Download data from external APIs, files in github repos, and files stored locally.

### Data processing

Process the data (select, filter, aggregate, align).

### Data storage

Store the data locally in files using a versioned format. 

### Data visualization

Create static and interactive visualizations of the data for particular hazards, hazard trends, etc., with an emphasis on geographic visualizations.

## Downloading and storing ThinkHazard! data

Run these from the repository root, which is where `hazard_digest.toml` and `data/` are looked up:

```bash
.venv/bin/pip install -e .
.venv/bin/hazard-digest fetch            # download everything and save a snapshot
.venv/bin/hazard-digest fetch --update   # resume an interrupted or unsaved download
.venv/bin/hazard-digest fetch --fresh    # discard a stored download and start again
.venv/bin/hazard-digest list             # show saved snapshots, oldest first
```

A full download covers every country, makes about 3,700 requests and takes roughly 35 to 95 minutes. The responses are kept in `data/partial/thinkhazard/` until the snapshot is saved. If that directory already holds a download, plain `fetch` refuses to run, so a forgotten flag cannot throw away a long download. After an incomplete download, nothing is saved: run `fetch --update` to fetch what is missing. Every snapshot stores all 11 hazard types, whatever `hazard_types` says in the config.

To try it on a few countries first, set `countries` in `hazard_digest.toml`, for example `countries = ["97"]` for Greece. A snapshot is only compared with earlier snapshots of the same country list.

### Processing

`process_thinkhazard` turns a loaded snapshot into one plot-ready GeoDataFrame per hazard type. It repairs invalid geometry, splits divisions at the antimeridian (Antarctica exempt), joins levels to boundaries, adds `level` (ordered categorical, `no-data` missing), `area` and `draw_order`, and returns the frames sorted by draw order. Nothing is saved; it is recomputed on each call.

```python
from hazard_digest.processing import process_thinkhazard
from hazard_digest.sources.thinkhazard_snapshot import load_thinkhazard

processed = process_thinkhazard(load_thinkhazard())
processed.hazards["FL"]   # GeoDataFrame, plot rows in order
processed.report          # repaired, split, exempt and dropped counts
```

### Snapshots

Each snapshot is a directory named by its UTC save time:

```
data/thinkhazard/20261215T093000Z/
  metadata.json            # scope, times, file hashes, content hash
  boundaries.geojson
  hazard_level_FL.csv      # one per hazard type
  changes.json             # only if an earlier snapshot of the same scope exists
```

If a new download is identical to the latest snapshot of its scope, nothing is written. Otherwise a new snapshot is saved and the changes (divisions added, removed or renamed, level changes, changed boundaries) are summarised and listed in `changes.json`. Load data from Python with `load_thinkhazard()` from `hazard_digest.sources.thinkhazard_snapshot`, not by reading the files.

## Visualization

Draw one static map per hazard type and region from a saved snapshot:

```bash
.venv/bin/hazard-digest plot                                  # globe, all 11 hazards, latest snapshot
.venv/bin/hazard-digest plot --region africa --hazard FL EQ   # repeat --region for more regions
.venv/bin/hazard-digest plot --region ar6:SAH --snapshot 20261215T074943Z --out ./outputs/thinkhazard --dpi 200
.venv/bin/hazard-digest plot --region africa --projection EPSG:6933
.venv/bin/hazard-digest regions                               # id, name, kind, one per line
```

Maps are written to `outputs/thinkhazard/<snapshot>/<region>/<TYPE>.png`. A region is `globe`, one of 7 continents (e.g. `africa`, `north-america`) or one of the 46 land IPCC AR6 reference regions (`ar6:<ACRONYM>`, e.g. `ar6:SAH`). A region sets the view only: every division is drawn, and the map is cropped to the region. From Python, use `plot_hazards()` from `hazard_digest.plotting`.

The vocabularies (hazard types and levels, AR6 regions, continent view boxes) are TOML files in `src/hazard_digest/reference/`.

AR6 region outlines use the IPCC AR6 WGI reference regions (CC BY 4.0): Iturbide, M., et al. (2022), *Implementation of FAIR principles in the IPCC: the WGI AR6 Atlas repository*, Scientific Data 9, 629. Source and checksum are in `src/hazard_digest/reference/NOTICE.md`.

## Credentials

Credentials are read from environment variables, falling back to a gitignored `.env` file. Never put them in `hazard_digest.toml`.

| Source | Variables |
|---|---|
| ThinkHazard! | none |
