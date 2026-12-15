# Hazard Digest MVP Planning Document

Hazard Digest is a lean ingest-process-persist-visualize library. Think natural hazard data at the regional scale, averaged over decades. The library downloads, processes, saves, and plots the data:

## Assumptions 

- Data is downloaded from APIs or public GitHub repos, or stored in local files
- Data is small enough to hold in memory, and save in csv files
- Multiple versions of the same data can be available, we need to be able to store and access each
- Regional aggregation of data can vary by source, plotting functionality must support each one

## MVP scope

Produce, test, and run code to perform the following:
- Download hazard-level data for all 11 ThinkHazard! hazard types, at ADM1 (regional) granularity, using the ThinkHazard! public API
- Download ADM1 boundary geometry from ThinkHazard!'s geojson routes (public, but not listed in API.md), so that codes match the hazard data
- Save data in a timestamped, versioned snapshot layout, as CSV (hazard data) and GeoJSON (boundaries)
- Report what changed when a new fetch differs from the previous snapshot
- Join hazard data to boundary geometry by division code, with an explicit, documented fallback for unmatched codes
- Produce static geographic plots of hazard levels per hazard type using geopandas + matplotlib, for a chosen region: the whole globe, one of 7 continents, or one of the IPCC AR6 WGI reference regions (land and land-ocean)

Out of scope for MVP (see "Follow-up work" below): ADM2 granularity, cartopy, interactive visualization.

## Key facts (ThinkHazard! API)

- Public API is documented at [GFDRR/thinkhazard API.md](https://github.com/GFDRR/thinkhazard/blob/master/API.md); base host is `https://www.thinkhazard.org`.
- Endpoints used (details and probe results in [stage-a-data-download.md](stage-a-data-download.md)):
  - `GET /en/report/{division_code}.json`: all hazard types and levels for one division
  - `GET /en/report/{division_code}.geojson`: a division and its direct children, with codes, names and geometry
  - `GET /sitemap.xml`: every division's report URL, used to list countries
- `GET /en/admindiv_hazardsets/{hazard_type}.json` lists ADM2 (district) divisions, not ADM1, and is not used.
- Hazard level mnemonics: `VLO` < `LOW` < `MED` < `HIG` (ordered), plus `no-data`.
- Hazard type mnemonics, 11 total: `FL` `UF` `CF` `EQ` `LS` `TS` `VA` `CY` `DG` `EH` `WF`.
- No documented auth or rate limit, but the live API is known to intermittently 404 on valid division codes (observed in third-party issue trackers), so download code must retry transient failures. An invalid code returns 200 with every level `no-data`.
- Division codes are GAUL-based. The World Bank Official Boundaries ADM1 layer uses different codes (e.g. `CHN001`) and cannot be joined by code, so it is not used.

## Cross-cutting design patterns

These two patterns are general architecture decisions, not specific to ThinkHazard!. They apply to every current and future data source (ThinkHazard!, and later IPCC Atlas / Copernicus) and should live in shared code rather than being reimplemented per source.

### Credential management

- Never place credentials in the committed TOML config.
- At load time, a source's download code checks environment variables first for any required credentials (e.g. `COPERNICUS_API_KEY`).
- Optionally, also check a gitignored local file (e.g. `.env` or a gitignored `secrets.toml`) as a fallback/convenience, loaded at startup if present.
- README documents which env vars each source needs. ThinkHazard! needs none for MVP, but the mechanism must exist so the next source (e.g. Copernicus CDS, which requires a personal API key) doesn't need rework.

### Snapshot versioning pattern

- Every data source writes snapshots under its own namespaced directory: `data/<source>/<timestamp>/` (UTC, e.g. `20261215T093000Z`), with a `metadata.json` alongside the source's files.
- `metadata.json` records: download timestamp, source URL(s)/params, and a content hash of the downloaded payload.
- Before writing a new snapshot, compute a hash of the complete freshly-downloaded payload for that source and compare it to the hash stored in the `metadata.json` of the latest existing snapshot with the same scope (for ThinkHazard!, the same country list):
  - **Identical**: skip writing a new snapshot; the existing latest snapshot is reused as-is.
  - **Different, or no prior snapshot exists**: write a new, complete snapshot directory (all files, even ones that didn't change) with fresh `metadata.json`.
- Comparison is whole-snapshot (all files for that source hashed/compared together), not per-file — simpler, and keeps every snapshot self-contained and independently loadable.
- This logic lives in one shared storage module used by every source's download routine, not duplicated per source.
- A load function defaults to the latest full-scope snapshot for a source but can load any snapshot by timestamp.

## Implementation plan

Each lettered group below is scoped to one implementation session per the project's session-scope convention (implementation + tests + checkbox update, then stop).

### A. Data download

Implementation detail: [stage-a-data-download.md](stage-a-data-download.md).

- [x] Fetch ADM1-level hazard data for a configurable list of hazard type mnemonics (default: all 11) from the ThinkHazard! API
- [x] Fetch ADM1 boundary geometry from ThinkHazard!'s geojson routes, filling null geometries from the per-division route
- [x] Add retry/backoff for transient ThinkHazard! API failures (observed intermittent 404s on valid codes)
- [x] When requests still fail after retries, warn that the download is incomplete and allow an update run that fetches only the missing data
- [x] Hazard type list lives in config (e.g. TOML), defaulting to all 11, overridable for local dev/testing
- [x] Use the shared credential-management pattern (see "Cross-cutting design patterns") for any future auth needs; no credentials required for ThinkHazard!

### B. Data storage / versioning

Implementation detail: [stage-b-data-storage.md](stage-b-data-storage.md).

- [x] Implement the shared snapshot-versioning pattern (see "Cross-cutting design patterns") as a reusable module, not source-specific code
- [x] Apply it to the MVP data, with hazard levels and boundaries together in one snapshot:
  ```
  data/
    thinkhazard/
      <timestamp>/
        metadata.json           # scope, params, source URL, times, content hash
        boundaries.geojson
        hazard_level_<TYPE>.csv # one CSV per hazard type, e.g. hazard_level_FL.csv
        changes.json            # differences from the previous snapshot, if any
  ```
- [x] When a new snapshot differs from the previous one, report divisions added, removed or renamed, hazard level changes and changed boundaries
- [x] Provide a `fetch` command to download and save, and a `list` command to show saved snapshots
- [x] Verify dedup behavior with a test: identical re-download produces no new snapshot directory; changed data produces a new one

### C. Data processing

Decisions on the data quirks from the [first full download](stage-a-data-download.md#appendix-data-findings-from-the-first-full-run), settled at the stage C design checkpoint:

- **Overlapping regions:** no clipping or dissolving; boundaries stay as the source gives them. Processing adds a `draw_order` column so that the region meant to be visible is drawn last: `no-data` divisions first, then larger area first within each group, ties broken by division code.
- **Entries without ADM1 divisions:** no processing action. They are absent from the download, so they never enter the join. Documented as a known coverage gap only.
- **Invalid geometry:** apply `shapely.make_valid` when loading boundaries into the in-memory frame (raw snapshot untouched), keep only polygonal parts of any resulting `GeometryCollection`, and log the count repaired.
- **Antimeridian:** divisions with a longitude span greater than 180° are split at the antimeridian (shift negative longitudes by +360°, intersect with the two halves, shift the eastern half back). Antarctica is exempt because its polygon encloses the pole; its rendering is checked in stage D. Everything stays in EPSG:4326.

- [x] Join hazard-level CSVs to boundary geometry on division code, per hazard type
- [x] Check that every hazard row has a boundary with the same division code; document findings
- [x] Documented fallback for unmatched codes: drop the unmatched region from the output and log a warning with the count/codes dropped (entries without ADM1 divisions are not part of this; they never appear in the download)
- [x] Repair invalid boundary geometry with `make_valid` at load time and log the count repaired
- [x] Split divisions spanning more than 180° of longitude at the antimeridian, exempting Antarctica; test with a synthetic crossing polygon
- [x] Add a `draw_order` column (`no-data` first, then larger area first, ties by division code); test with overlapping synthetic regions
- [x] Encode hazard level mnemonics as an ordered categorical (`VLO` < `LOW` < `MED` < `HIG`) for consistent coloring, treating `no-data` as missing
- [x] Processed output is recomputed in-memory from versioned raw snapshots each run — not separately persisted/versioned for MVP

### D. Data visualization

Implementation detail: [stage-d-data-visualization.md](stage-d-data-visualization.md).

Decisions settled at the stage D design checkpoint: regions crop the view and never filter or cut the data; continents are hand-defined view boxes; AR6 regions come from a vendored copy of the official GeoJSON (46 land and land-ocean regions plottable, the 12 ocean regions rejected); the globe uses Robinson and other regions a centred Lambert azimuthal equal-area projection, overridable; there is a `plot` command and a `regions` command.

- [ ] Explicit vocabularies as static TOML files in `src/hazard_digest/reference/` (hazard types and levels, AR6 regions, continents), read by the config, processing and plotting code
- [ ] Region registry: `globe`, 7 continents (view boxes in TOML) and 46 AR6 regions (vendored GeoJSON with licence notice), with ids like `africa` and `ar6:SAH`
- [ ] Fit the view and projection to a region, including regions that cross the antimeridian or the poles, and clip divisions for drawing only
- [ ] For each hazard type and region, produce one static choropleth map of ADM1 divisions colored by ordered hazard level, using geopandas + matplotlib
- [ ] Include title (hazard type and region), legend (4-class ordered scale plus "no data"), AR6 region outline, and a source/snapshot-timestamp annotation with the AR6 attribution where needed
- [ ] Save plots as PNG files under `outputs/thinkhazard/<snapshot>/<region>/`
- [ ] Add `hazard-digest plot` and `hazard-digest regions` commands
- [ ] Render and inspect by hand: globe, each continent, a set of AR6 regions; record how Antarctica renders

## Follow-up work (explicitly out of scope for MVP)

- ADM2 (district-level) hazard data and boundaries
- Cartopy-based or interactive (e.g. plotly/folium) visualization
- An alternative boundary source, if ThinkHazard!'s geojson routes change or their simplified geometry is too coarse
- Configurable admin level at download time (MVP hardcodes ADM1)
- Dimming or masking divisions outside an AR6 region outline, and plotting AR6 ocean regions
- Other region sets from the Atlas repository (WGII continental regions, monsoons, river basins, small islands)
