# Hazard Digest

Download natural hazard data, keep versioned local copies, and draw maps from them. Two sources are supported, and you can draw them side by side:

- [ThinkHazard!](https://www.thinkhazard.org) (GFDRR) rates about 3,400 first-level administrative divisions (provinces, states, regions) worldwide as *very low*, *low*, *medium* or *high* hazard for 11 hazard types: river, urban and coastal flood, earthquake, landslide, tsunami, volcano, cyclone, water scarcity, extreme heat and wildfire. Hazard Digest downloads those ratings and boundaries and saves them as dated snapshots, so you can see what changed between downloads.
- [IPCC AR6](https://doi.org/10.1038/s41597-022-01739-y) Atlas data gives the projected direction of change of 35 climatic impact-drivers (river flood, fire weather, aridity, sea ice and more) for each AR6 reference region, land and ocean. It ships with the repository and needs no download.

Maps are static PNGs, drawn for the whole globe, a continent, or an AR6 reference region, over Natural Earth coastlines. The `compare` command puts a ThinkHazard! map and an AR6 map next to each other, with the region outlines of either source drawn on both.

![River flood hazard level in Africa](docs/images/river-flood-africa.png)

## Status

Early (v0.0.1), command line and Python library, two data sources.

| Works today | Planned |
|---|---|
| ThinkHazard! hazard levels at first-level (ADM1) granularity, downloaded on demand | Copernicus Climate Atlas as a further source |
| IPCC AR6 projected change of 35 climatic impact-drivers by AR6 region, bundled (local use only, see [licence](#ipcc-ar6-climatic-impact-driver-projections)) | District-level (ADM2) data |
| Side-by-side comparison of ThinkHazard! and AR6 maps, with outlines from either source (`--outlines`) | Interactive maps, hazard trends |
| Versioned local snapshots and change reports (ThinkHazard!) | |
| Static PNG maps for the globe, 7 continents and 46 IPCC AR6 land regions (plus 12 ocean regions for AR6), with Natural Earth coastlines | |

## Quick start

You need Python 3.11 or newer and an internet connection.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Installing pulls in geopandas and friends; the first install can take a few minutes. The commands below assume the venv is active. Run them from the repository root, which is where `hazard_digest.toml` and `data/` are looked up.

**1. Download a small sample.** A full download takes more than half an hour (see [Downloading](#downloading-and-snapshots)), so start with one country. In `hazard_digest.toml`, set `countries = ["97"]` (Greece), then:

```bash
hazard-digest fetch
hazard-digest list        # prints the snapshot id, e.g. 20261215T074943Z
```

**2. Draw a map.** Use the snapshot id from `list`:

```bash
hazard-digest plot --snapshot <snapshot-id> --hazard FL --region europe
```

The command prints the files it wrote, here `outputs/thinkhazard/<snapshot-id>/europe/FL.png`.

Plain `hazard-digest plot` uses the latest snapshot of *all* countries and stops with "No snapshot for scope all countries ... Run `hazard-digest fetch` first" if you only have a sample. Once you have run `fetch` with `countries = []` (the default), `hazard-digest plot` draws the globe for all 11 hazards.

To see which hazard codes and regions you can ask for:

```bash
hazard-digest hazards     # FL  River flood ...
hazard-digest regions     # globe, continents, ar6:<ACRONYM> ...
```

## Commands

Every command has `--help`. Commands group by what you do:

| Step | Command | What it does |
|---|---|---|
| Get data | `fetch` | Download everything and save a snapshot |
| | `fetch --update` | Resume an interrupted or unsaved download |
| | `fetch --fresh` | Discard a stored download and start again |
| Look around | `list` | Show saved snapshots, oldest first |
| | `hazards` | List hazard codes and names |
| | `regions` | List region ids, names and kinds |
| Draw maps | `plot` | Draw hazard maps from a data source |
| | `compare` | [Draw two sources side by side](#comparing-sources) |

`hazards`, `regions` and `plot` accept `--source`: `thinkhazard` (default) or [`ar6`](#ipcc-ar6-climatic-impact-driver-projections). Output of both is tab separated, one entry per line.

### `plot` options

| Option | Meaning | Default |
|---|---|---|
| `--source NAME` | `thinkhazard` or `ar6` | `thinkhazard` |
| `--region ID` | `globe`, a continent such as `africa` or `north-america`, or `ar6:<ACRONYM>` such as `ar6:SAH`. Repeat for several regions | `globe` |
| `--hazard CODE ...` | Hazard codes from `hazards`, e.g. `FL EQ` | all of the source |
| `--snapshot ID` | Snapshot id from `list` | latest all-country snapshot |
| `--out DIR` | Output folder | `outputs/<source>` |
| `--projection CRS` | Any map projection [pyproj](https://pyproj4.github.io/pyproj/) accepts, e.g. `EPSG:6933` | equal-area, centred on the region |
| `--dpi N` | Image resolution | 150 |

Maps are written to `outputs/thinkhazard/<snapshot>/<region>/<CODE>.png`. A region only sets the view: every division is drawn and the map is cropped to the region.

## Comparing sources

`compare` draws two sources side by side over the same region:

```bash
hazard-digest compare thinkhazard ar6 --hazard FL --region africa
hazard-digest compare ar6 thinkhazard --hazard aridity --region ar6:MED
```

The first source takes precedence: its unit outlines (ADM1 divisions or AR6 regions) are drawn on both maps, and `--hazard` takes its codes. `--outlines <source>` draws the outlines of either source instead, for example `compare ar6 thinkhazard --outlines thinkhazard` shows the ADM1 lines on both maps. Without `--hazard`, every hazard that has a match is drawn. The two maps say different things: ThinkHazard! rates the hazard level, AR6 the projected direction of change.

| ThinkHazard! | AR6 |
|---|---|
| `FL` | `river-flood` |
| `UF` | `pluvial-flood` |
| `CF` | `coastal-flood` |
| `LS` | `landslide` |
| `CY` | `tropical-cyclone` |
| `DG` | `hydrological-drought` (default), `aridity`, `agricultural-drought` |
| `EH` | `extreme-heat` |
| `WF` | `fire-weather` |

`EQ`, `TS` and `VA` have no match. To see `aridity` or `agricultural-drought`, put `ar6` first. The matches are made from the hazard names and have not been checked against ThinkHazard!'s definitions.

`--region`, `--snapshot`, `--projection` and `--dpi` work as for `plot`; `--out` defaults to `outputs/compare/<first>-vs-<second>`. Images are written to `<out>/<snapshot>/<region>/<hazard>.png`, where the snapshot is the ThinkHazard! one. Ocean regions cannot be compared, as ThinkHazard! has no data for them. These images contain AR6 data: keep them local and do not share them.

## Configuration and credentials

Settings live in `hazard_digest.toml` in the repository root (use `fetch --config PATH` for another file). All keys have defaults.

| Key | Meaning | Default |
|---|---|---|
| `[thinkhazard] countries` | ThinkHazard! country codes to download; empty means all | `[]` |
| `[thinkhazard] base_url` | Root URL of ThinkHazard! | `https://www.thinkhazard.org` |
| `[thinkhazard] extra_country_codes` | Countries the sitemap lookup misses | `["105", "176", "91"]` |
| `[http] max_workers` | Concurrent requests | 2 |
| `[http] delay_seconds` | Pause each worker takes after a request | 1.0 |
| `[http] timeout_seconds`, `max_attempts`, `backoff_seconds`, `max_consecutive_failures` | Retry and give-up behaviour | 60, 5, 1.0, 20 |

`hazard_types` is also accepted in the file, but `fetch` currently ignores it: every snapshot stores all 11 hazard types. Use `plot --hazard` to choose what to draw.

ThinkHazard! needs no credentials. For future sources, credentials are read from environment variables, falling back to a gitignored `.env` file. Never put them in `hazard_digest.toml`.

## Downloading and snapshots

A full download covers every country, makes about 3,700 requests and takes roughly 35 to 95 minutes. It is deliberately slow (two workers, a pause after each request) to be considerate to a public service. Please keep it that way.

- Responses are kept in `data/partial/thinkhazard/` until the snapshot is saved.
- If that folder already holds a download, plain `fetch` refuses to run, so a forgotten flag cannot throw away a long download. Use `--update` to resume or `--fresh` to start over.
- After an incomplete download nothing is saved: run `fetch --update` to fetch what is missing.
- If a new download is identical to the latest snapshot of the same country list, nothing is written. Otherwise a new snapshot is saved and the changes (divisions added, removed or renamed, level changes, changed boundaries) are summarised and written to `changes.json`.
- A sample snapshot is only compared with earlier snapshots of the same country list.

Each snapshot is a folder named by its UTC save time:

```
data/thinkhazard/20261215T093000Z/
  metadata.json            # scope, times, file hashes, content hash
  boundaries.geojson
  hazard_level_FL.csv      # one per hazard type
  changes.json             # only if an earlier snapshot of the same scope exists
```

`data/` is gitignored. Snapshots are yours to keep, copy or delete.

## From Python

The commands are thin wrappers around a small library. Load snapshots with `load_thinkhazard()` rather than reading the files directly.

```python
from hazard_digest.sources.thinkhazard_snapshot import load_thinkhazard
from hazard_digest.processing import process_thinkhazard
from hazard_digest.sources.thinkhazard_layers import thinkhazard_layers
from hazard_digest.plotting import plot_hazards

processed = process_thinkhazard(load_thinkhazard())   # latest all-country snapshot
processed.hazards["FL"]                               # GeoDataFrame, rows in plot order
processed.report                                      # repaired, split, exempt and dropped counts

plot_hazards(thinkhazard_layers(processed, ["FL"]), regions=["africa"])
```

`process_thinkhazard` turns a snapshot into one plot-ready GeoDataFrame per hazard type: it repairs invalid geometry, splits divisions at the antimeridian (Antarctica exempt), joins levels to boundaries, and adds `level`, `area` and `draw_order`. Nothing is saved; it is recomputed on each call.

The vocabularies (hazard types and levels, AR6 regions, continent view boxes) are TOML files in `src/hazard_digest/reference/`.

## Data sources, licences and attribution

| Data | Source | Terms |
|---|---|---|
| Hazard levels and ADM1 boundaries | [ThinkHazard!](https://www.thinkhazard.org) by GFDRR | Check the ThinkHazard! site for its terms of use and for what the levels mean. Maps carry a "Source: ThinkHazard! (GFDRR)" note |
| Coastlines | Natural Earth 50m land | Public domain. Source and checksum are in `src/hazard_digest/reference/NOTICE.md` |
| AR6 region outlines | IPCC AR6 WGI reference regions | CC BY 4.0. Iturbide, M., et al. (2022), *Implementation of FAIR principles in the IPCC: the WGI AR6 Atlas repository*, Scientific Data 9, 629. Source and checksum are in `src/hazard_digest/reference/NOTICE.md` |

The Hazard Digest code is released under the [MIT licence](LICENSE). The licence does not cover the data: the files in `data/assets/` and `src/hazard_digest/reference/` that come from others, or that are listed below, keep their own terms.

### IPCC AR6 climatic impact-driver projections

`data/assets/` holds projected changes in climatic impact-drivers by region. Plot them with `--source ar6`, from the repository root; no download is needed:

```bash
hazard-digest hazards --source ar6    # river-flood, fire-weather, sea-ice, ...
hazard-digest plot --source ar6 --hazard river-flood --region africa
hazard-digest plot --source ar6       # every driver for the globe
```

**These maps are for local use only: do not share them.** They are adapted from CC BY-NC-ND 4.0 material. Maps are written to `outputs/ar6/<region>/<code>.png`, which git ignores.

Each AR6 reference region gets one colour: orange for a projected increase and purple for a decrease (darker for high confidence), pale neutral for low confidence in the direction, hatched white where not broadly relevant. `ar6` also covers the 12 ocean regions, such as `ar6:SOO`. AR6 maps show Natural Earth land, as a pale fill under the regions with a thin coastline over them; on maps of ocean-only drivers the land is only that pale fill, and a note says it is not assessed. North Africa, Pacific and the three "Arctic ..." regions of the table have no outline and are not drawn.

The data can also be loaded from Python:

```python
from hazard_digest.sources.ar6_cid import load_ar6_cid

data = load_ar6_cid()   # reads data/assets/, so run from the repository root
data.table              # also: data.region_codes, data.taxonomy
```

| File | Content | Licence |
|---|---|---|
| `ipcc_ar6_ts5_table.csv` | IPCC AR6 WGI Technical Summary, Table TS.5 | CC BY-NC-ND 4.0 (© IPCC): **non-commercial use only, no sharing of modified versions** |
| `ar6_region_codes.csv` | Region names matched to AR6 acronyms | CC BY 4.0 |
| `cid_eu_taxonomy.csv` | Impact-drivers matched to EU Taxonomy hazards (unreviewed) | CC BY 4.0 |

> **Disclaimer.** The IPCC file is an unofficial transcription of Table TS.5 and is not endorsed by the IPCC. It gives a combined assessment for the mid-21st century under RCP4.5, SSP2-4.5, SRES A1B or higher scenarios (about 2.0°C to 2.4°C of global warming), not a result for any single scenario. Observed-trend and attribution markers and region-specific footnotes are not included. Consult the original before relying on any cell.

Citations and details are in [data/assets/NOTICE.md](data/assets/NOTICE.md).

## Development

```bash
pip install -e ".[dev]"
python -m pytest tests/ -v      # offline; tests that call external services are marked `live`
mypy
```

The design is documented in [docs/specifications](docs/specifications): start with the [MVP plan](docs/specifications/hazard-digest-mvp-plan.md), which links to one document per stage (download, storage, processing, visualization) and to the [usability changes](docs/specifications/mvp-usability-features.md). Work on the IPCC AR6 data is in [stage E](docs/specifications/stage-e-ar6-cid-data.md).
