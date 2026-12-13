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
- Download ADM1 boundary geometry from the World Bank Official Boundaries service, with ThinkHazard!'s own (undocumented) geojson endpoints used as a cross-check for code alignment
- Save data in a timestamped, versioned snapshot layout, as CSV (hazard data) and GeoJSON (boundaries)
- Join hazard data to boundary geometry by division code, with an explicit, documented fallback for unmatched codes
- Produce static geographic plots of hazard levels per hazard type using geopandas + matplotlib

Out of scope for MVP (see "Follow-up work" below): ADM2 granularity, cartopy, interactive visualization.

## Key facts (ThinkHazard! API)

- Public API is documented at [GFDRR/thinkhazard API.md](https://github.com/GFDRR/thinkhazard/blob/master/API.md); base host is `https://www.thinkhazard.org`.
- Hazard-level endpoints:
  - `GET /en/report/{division_code}.json` — all hazard types/levels for one division
  - `GET /en/report/{division_code}/{hazard_type}.json` — full report detail for one division + hazard type
  - `GET /en/admindiv_hazardsets/{hazard_type}.json` — divisions + hazard level for one hazard type (scope/granularity to be confirmed empirically during implementation — not fully specified in API.md)
  - `GET /en/hazardcategory/{hazard_type}/{hazard_level}.json` — recommendation text for a category
- Hazard level mnemonics: `VLO` < `LOW` < `MED` < `HIG` (ordered).
- Hazard type mnemonics: 11 total (e.g. `FL` river flood, `EQ` earthquake, `VO` volcano, etc. — full list to be confirmed from the API/source during implementation).
- No documented auth or rate limit, but the live API is known to intermittently 404 on valid division codes (observed in third-party issue trackers) — download code must tolerate/retry transient failures.
- ThinkHazard! does not expose boundary geometry in its documented public API. Its division codes derive from the World Bank's Global Administrative Divisions (GAD) service. The ThinkHazard! web app itself has undocumented internal `report_geojson` / `report_overview_geojson` routes that return a division's children as GeoJSON — not part of the committed public API, but useful as a cross-check.

## Cross-cutting design patterns

These two patterns are general architecture decisions, not specific to ThinkHazard!. They apply to every current and future data source (ThinkHazard!, World Bank boundaries, and later IPCC Atlas / Copernicus) and should live in shared code rather than being reimplemented per source.

### Credential management

- Never place credentials in the committed TOML config.
- At load time, a source's download code checks environment variables first for any required credentials (e.g. `COPERNICUS_API_KEY`).
- Optionally, also check a gitignored local file (e.g. `.env` or a gitignored `secrets.toml`) as a fallback/convenience, loaded at startup if present.
- README documents which env vars each source needs. ThinkHazard! and the World Bank boundary service need none for MVP, but the mechanism must exist so the next source (e.g. Copernicus CDS, which requires a personal API key) doesn't need rework.

### Snapshot versioning pattern

- Every data source writes snapshots under its own namespaced directory: `data/<source>/<ISO8601-timestamp>/`, with a `metadata.json` alongside the source's files.
- `metadata.json` records: download timestamp, source URL(s)/params, and a content hash of the downloaded payload.
- Before writing a new snapshot, compute a hash of the complete freshly-downloaded payload for that source and compare it to the hash stored in the latest existing snapshot's `metadata.json`:
  - **Identical**: skip writing a new snapshot; the existing latest snapshot is reused as-is.
  - **Different, or no prior snapshot exists**: write a new, complete snapshot directory (all files, even ones that didn't change) with fresh `metadata.json`.
- Comparison is whole-snapshot (all files for that source hashed/compared together), not per-file — simpler, and keeps every snapshot self-contained and independently loadable.
- This logic lives in one shared storage module used by every source's download routine, not duplicated per source.
- A load function defaults to the latest snapshot for a source but can load any snapshot by timestamp.

## Implementation plan

Each lettered group below is scoped to one implementation session per the project's session-scope convention (implementation + tests + checkbox update, then stop).

### A. Data download

- [ ] Fetch ADM1-level hazard data for a configurable list of hazard type mnemonics (default: all 11) from the ThinkHazard! API
- [ ] Fetch ADM1 boundary geometry from the World Bank Official Boundaries service
- [ ] Fetch a small sample of ThinkHazard!'s own geojson (`report_geojson`/`report_overview_geojson`) per country, for use as a code-alignment cross-check in group C
- [ ] Add retry/backoff for transient ThinkHazard! API failures (observed intermittent 404s on valid codes)
- [ ] Hazard type list lives in config (e.g. TOML), defaulting to all 11, overridable for local dev/testing
- [ ] Use the shared credential-management pattern (see "Cross-cutting design patterns") for any future auth needs; no credentials required for ThinkHazard!/World Bank themselves

### B. Data storage / versioning

- [ ] Implement the shared snapshot-versioning pattern (see "Cross-cutting design patterns") as a reusable module, not source-specific code
- [ ] Apply it to both MVP sources; proposed layout:
  ```
  data/
    thinkhazard/
      <ISO8601-timestamp>/
        metadata.json           # params, source URLs, download time, content hash
        hazard_level_<TYPE>.csv # one CSV per hazard type, e.g. hazard_level_FL.csv
    boundaries/
      world_bank_adm1/
        <ISO8601-timestamp>/
          metadata.json
          boundaries.geojson
  ```
- [ ] Verify dedup behavior with a test: identical re-download produces no new snapshot directory; changed data produces a new one

### C. Data processing

- [ ] Join hazard-level CSVs to boundary geometry on division code, per hazard type
- [ ] Validate code alignment between ThinkHazard! and World Bank division codes using the geojson cross-check fetched in group A; document findings
- [ ] Documented fallback for unmatched codes: drop the unmatched region from the output and log a warning with the count/codes dropped
- [ ] Encode hazard level mnemonics as an ordered categorical (`VLO` < `LOW` < `MED` < `HIG`) for consistent coloring
- [ ] Processed output is recomputed in-memory from versioned raw snapshots each run — not separately persisted/versioned for MVP

### D. Data visualization

- [ ] For each hazard type, produce one static choropleth map of ADM1 regions colored by ordered hazard level, using geopandas + matplotlib
- [ ] Include title (hazard type), legend (4-class ordered scale), and a source/snapshot-timestamp annotation
- [ ] Save plots as PNG files

## Follow-up work (explicitly out of scope for MVP)

- ADM2 (district-level) hazard data and boundaries
- Cartopy-based or interactive (e.g. plotly/folium) visualization
- Revisiting ThinkHazard!'s internal geojson endpoints as a primary (not just cross-check) boundary source, if GFDRR documents/commits to them
- Configurable admin level at download time (MVP hardcodes ADM1)
