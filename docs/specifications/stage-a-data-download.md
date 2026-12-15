# Stage A: Data Download

Implementation plan for group A of [hazard-digest-mvp-plan.md](hazard-digest-mvp-plan.md). The MVP plan says what to build; this document says how.

## Scope

Stage A downloads ThinkHazard! ADM1 hazard levels and boundaries and returns them **in memory**. The only files it writes are the partial download record, used to resume an incomplete download. Snapshots, change reports and the user-facing `fetch` command belong to stage B.

## Verified API behaviour

Probed against `https://www.thinkhazard.org` on 2026-12-14.

| Request | Returns | Used for |
|---|---|---|
| `GET /sitemap.xml` (~10 MB) | ~42,000 report URLs of the form `/en/report/{code}-{slug}` | Listing countries |
| `GET /en/report/{code}.geojson` | The division plus its direct children (urban areas excluded): `code`, `name`, geometry | ADM1 codes, names, boundaries |
| `GET /en/report/{code}.json` | All 11 hazard types with their levels | Hazard levels |

- **Hazard types:** `FL UF CF EQ LS TS VA CY DG EH WF`.
- **Levels:** `VLO LOW MED HIG`, plus `no-data`.
- **Geometry:** simplified, in Web Mercator (EPSG:3857), in metres.
- **Null geometry:** a child can have `geometry: null` (seen in 1 of 24 Icelandic regions). Requesting that division directly returns its shape.
- **Invalid codes:** `report/999999999.json` returns **200** with every level `no-data`, while `report/999999999.geojson` returns **500**. A 200 does not prove a code exists, so division codes must only come from the geojson responses, and country codes are checked against the sitemap.
- **Codes:** they match GAUL codes (all 13 Greek regions did). `0` is a valid code. ThinkHazard! stores codes as strings.
- **Stability:** two back-to-back requests were byte-identical. Feature order differs between the plain and per-hazard geojson routes, so we sort by code and do not rely on server order.
- **Errors:** `admindiv_hazardsets/FL.json` returned one 502, then succeeded. Stage A does not use it (it lists ADM2 districts).

The geojson route is public but not listed in `API.md`, so it can change without notice.

## Listing countries

The API has no country list. A sitemap entry is treated as a country when no other entry's slug is a hyphen-delimited prefix of its own. On 2026-12-14 this gave 284 entries.

The sitemap is fetched for every new download, including when `countries` is set. A configured country that is not in the derived list (extras included) raises before anything else is requested: a mistyped code would otherwise block completion, and an ADM1 code would pass its ADM2 districts off as ADM1. An extra code that is not in the sitemap is skipped with a warning.

The rule misses countries whose name starts with another country's name. Three are known, and go in config as `extra_country_codes`: Guinea-Bissau (105), Netherlands Antilles (176), West Bank and Gaza (91). Countries absent from our checks could be missed the same way; the fetch logs the country count so a change is visible.

## Module layout

```
src/hazard_digest/
  config.py              # load TOML into a dataclass
  credentials.py         # env var, then .env
  http.py                # GET with timeout, retry, backoff
  sources/
    __init__.py
    thinkhazard.py       # parsing and fetch orchestration
    partial.py           # partial download record
tests/
  conftest.py            # fake client; keeps pytest temporary files in ./tmp
  fixtures/thinkhazard/  # small trimmed copies of real responses
  test_config.py
  test_credentials.py
  test_http.py
  test_thinkhazard.py
  test_partial.py
hazard_digest.toml       # default configuration
```

## Function overview

| Module | Function | Does |
|---|---|---|
| `config` | `load_config(path=None) -> Config` | Reads TOML; missing file or keys fall back to defaults; rejects unknown keys and hazard mnemonics |
| `credentials` | `get_credential(name, env_file=".env") -> str \| None` | Environment variable first, then the `.env` file |
| `http` | `HttpClient.get_json(url)` | GET and decode JSON, with retries |
| `http` | `HttpClient.get_text(url) -> str` | GET text (sitemap), with retries |
| `thinkhazard` | `parse_country_codes(sitemap_xml, extra) -> list[str]` | Applies the country rule; sorted, no duplicates |
| `thinkhazard` | `parse_divisions(geojson, country_code) -> list[Division]` | Splits off the country feature; returns its ADM1 children |
| `thinkhazard` | `parse_levels(report, code) -> dict[str, str]` | Maps hazard type to level; raises on a missing type or unknown level |
| `thinkhazard` | `list_country_codes(client, config) -> list[str]` | Fetches the sitemap; returns all countries, or `config.countries` after checking them |
| `thinkhazard` | `fetch_country_divisions(client, code, config=None) -> list[Division]` | Fetches one country; fills in null geometries one division at a time |
| `thinkhazard` | `fetch_division_levels(client, code, config=None) -> dict[str, str]` | Fetches one division's levels |
| `thinkhazard` | `fetch_thinkhazard(config, client=None, update=False, partial_dir=...) -> FetchResult` | **Entry point.** Downloads everything, or with `update=True` only what is missing |
| `partial` | `PartialRecord.start(path, config, country_codes)` | Discards any earlier record and writes a new manifest |
| `partial` | `PartialRecord.resume(path, config) -> PartialRecord \| None` | Opens an existing record; raises if the config differs; `None` if there is none |
| `partial` | `record.load(kind, code)` / `record.save(kind, code, payload)` | Reads or atomically writes one response |
| `partial` | `record.clear()` | Deletes the record |

The `parse_*` functions do no network access, so most tests target them directly.

### Data structures

```python
@dataclass(frozen=True)
class Division:
    code: str
    name: str
    country_code: str
    country_name: str
    geometry: BaseGeometry | None   # shapely, EPSG:3857

@dataclass(frozen=True)
class ThinkHazardData:
    hazards: dict[str, pandas.DataFrame]   # one per configured hazard type
    boundaries: geopandas.GeoDataFrame     # EPSG:4326
    source_info: dict                      # base URL, params, request and country counts

@dataclass(frozen=True)
class FetchResult:
    data: ThinkHazardData | None    # None while anything is missing
    missing_countries: list[str]    # their regions are not yet known
    missing_divisions: list[str]    # geometry or levels not fetched
    record: PartialRecord           # stage B calls record.clear() after saving

    @property
    def complete(self) -> bool: ...
```

Columns, with rows sorted by `division_code` (as a string):

- `hazards[type]`: `division_code, division_name, country_code, country_name, hazard_level`
- `boundaries`: `division_code, division_name, country_code, country_name, geometry`

`source_info` holds no timestamp; stage B adds it when saving. Its request count is the number of responses that make up the data, so a resumed run reports the same value as a clean one.

## Configuration

```toml
[thinkhazard]
base_url = "https://www.thinkhazard.org"
hazard_types = ["FL", "UF", "CF", "EQ", "LS", "TS", "VA", "CY", "DG", "EH", "WF"]
countries = []                               # country codes; empty means all
extra_country_codes = ["105", "176", "91"]

[http]
timeout_seconds = 60
max_attempts = 5
backoff_seconds = 1.0                        # doubles after each attempt
max_workers = 2
delay_seconds = 1.0                          # each worker waits this long after a request
max_consecutive_failures = 20
```

`hazard_types` filters the output only. One request returns all types, so it does not reduce download time. For quick development runs, set `countries`.

No credentials are needed. `get_credential` exists so the next source does not need rework.

## Errors and retries

- **Retry** on connection errors, timeouts, 429, any 5xx, and 404 (ThinkHazard! is reported to 404 intermittently on valid codes). Other statuses fail at once.
- **Pacing:** each worker waits `delay_seconds` after every request, to go easy on a public service. The site has no `robots.txt` and no documented rate limit.
- **`Retry-After`:** when a 429 or 503 carries it, wait at least that long before retrying.
- **Identification:** requests send `User-Agent: hazard-digest`, with no personal details.
- **A request that still fails** is recorded as missing and the download carries on. A response that fails to parse counts as failed and is not stored.
- **Site outage:** after `max_consecutive_failures` failed requests in a row, stop sending requests. Everything already fetched is kept.
- **Sitemap failure** raises `FetchError`, since there is nothing to fetch without the country list.
- **Sanity checks** raise when no countries are found, or when a complete download has no divisions or only `no-data` levels.
- **Countries with no ADM1 children** (e.g. code `0`) are skipped and logged.
- A division that still has no geometry after the direct request is kept, with a warning.

## Incomplete downloads and resume

Every successful response is stored as it arrives, so an interrupted or crashed run can be resumed too.

```
data/partial/thinkhazard/
  manifest.json              # base URL, countries, hazard types, extra codes, country list, start time
  countries/<code>.geojson
  geometries/<code>.geojson  # direct requests that fill null geometries
  levels/<code>.json
```

- **Incomplete run:** `fetch_thinkhazard` logs a warning that the download is incomplete, with the number of missing countries and divisions, and returns `data=None`. An incomplete record is never processed or plotted.
- **Update:** `update=True` requests only what is not yet stored. A country that now succeeds adds its divisions to the list still to fetch. The record's age is logged, because resuming much later could mix two ThinkHazard! publications.
- **Config change:** updating with a different base URL, countries or extra codes raises. `hazard_types` may change, since it only filters the output and every stored response holds all types.
- **Nothing to update:** `update=True` without a record logs this and starts a new download.
- **Fresh run:** `update=False` discards any existing record, with a warning, but only after the sitemap has been fetched and `countries` checked.
- **Completion:** `data` is returned and the record is **kept**. Stage B calls `record.clear()` after the snapshot is saved (or found unchanged), so a failed save loses nothing.

A division that fails permanently blocks completion. We will handle that if it happens.

## Cost of a full run

About 285 country requests plus one per ADM1 division (roughly 3,100 to 3,500), so around 3,700 in all. At the 0.2 to 2 s per request seen while probing, 2 workers and a 1 s delay, expect about 35 to 95 minutes (0.7 to 1.7 requests per second). Progress is logged per country.

## Tests

Offline by default, using a fake client that serves fixtures.

| Test | Checks |
|---|---|
| Config defaults | All 11 types with no file |
| Config override and validation | Subset accepted; unknown type or key raises |
| Credentials | Env var beats `.env`; absent gives `None` |
| Retry then succeed | 502 and 404 are retried, with backoff (sleep mocked) |
| Retry exhausted | `FetchError` after `max_attempts` |
| Pacing | Waits `delay_seconds` after each request; honors `Retry-After`; sends the `User-Agent` |
| No retry | 400 fails on the first attempt |
| Country rule | Keeps countries, drops ADM1/ADM2, adds extras (Guinea and Guinea-Bissau case) |
| Parse divisions | Country feature excluded; code `0` handled; codes are strings |
| Parse levels | `no-data` kept; missing type or unknown level raises |
| Null geometry | Filled from the direct request; kept with a warning if still null |
| End to end | Column names, row order, CRS 4326, output unchanged when feature order is shuffled |
| Partial failure | Other requests finish; warning logged; `data` is `None`; missing codes listed |
| Update | Only missing requests are sent; a recovered country's divisions are fetched; result equals a clean run |
| Update guards | Changed config raises, changed `hazard_types` does not; no record starts a new download |
| Country check | A configured code that is not a country raises; an existing record survives |
| Fresh run | An existing record is discarded |
| Circuit breaker | Stops after the configured consecutive failures and keeps what was fetched |
| All `no-data` | Raises |
| Live smoke test (`-m live`, opt-in) | Greece only: 13 divisions, all 11 types |

## Project setup

- `pyproject.toml` (done): `requests` and `geopandas` added; `toml` dropped in favour of `tomllib`; `dev` extra with `pytest`; `live` marker registered and excluded by default.
- `.gitignore`: add `.env`, `secrets.toml`, `data/thinkhazard/`, `data/boundaries/`, `data/partial/`.

## Handoff to stage B

- The `fetch` command exposes `--update`, and calls `record.clear()` once the data is safely saved.
- Hash a canonical serialisation: sorted rows, coordinates rounded to 6 decimals, so library float noise does not create new snapshots.
- Report what changed against the previous snapshot: divisions added or removed, level changes per hazard type, boundaries that differ.
- Compare only with snapshots fetched with the same `countries`, so a test run does not look like mass removal. Snapshots always store all hazard types (see [stage-b-data-storage.md](stage-b-data-storage.md)).

## Done when

- The functions above exist and offline tests pass.
- The live smoke test passes.
- One full run completes, and its country, division and null-geometry counts are recorded here.
- Group A checkboxes are updated in the MVP plan.

**Status (2026-12-14):** done. Offline tests, the live smoke test and one full run pass.

## Full run results

Run on 2026-12-14, 42 minutes, no failed requests.

| Count | Value |
|---|---|
| Countries | 287 (280 with ADM1 divisions) |
| Divisions | 3,442, all codes unique |
| Null geometries | 14 in country responses, all filled by direct requests; 0 remaining |
| Responses | 3,743 (287 countries, 14 geometries, 3,442 levels) |

No sitemap entry was left unexplained (neither a country, an ADM1 division, nor named below one), so no further missed country was found.

Data quirks seen in this run are listed in the [appendix](#appendix-data-findings-from-the-first-full-run).

## Appendix: data findings from the first full run

Observed on 2026-12-14 in the responses of the full run. The download keeps all of these as the source gives them; how to treat them is open for stages C and D.

### Entries with no ADM1 divisions

These are absent from the output. "Covered" is the share of the entry's area that divisions of other countries occupy.

| Code | Name | Covered | Report levels |
|---|---|---|---|
| 0 | Sovereign Base Areas of Akrotiri and Dhekelia (U.K.) | 99% | all `no-data` |
| 25 | Bassas da India | 100% | not checked |
| 80 | Europa Island | 100% | not checked |
| 96 | Glorioso Island | 100% | not checked |
| 131 | Juan de Nova Island | 100% | not checked |
| 407818 | Jammu and Kashmir | 97% | all `no-data` |
| 407819 | Jammu and Kashmir | 100% | all `no-data` |

### Overlapping regions

Pairs of countries with divisions that overlap by more than half of the smaller one's area. On a map, one would paint over the other.

| Codes | Overlap |
|---|---|
| 264899, 75008 | Kosovo is listed twice, 5 divisions each, all `no-data` in both |
| 176 with 75001-75005, 75007 | Netherlands Antilles repeats the separate islands |
| 267, 91 | West Bank overlaps West Bank and Gaza |
| 110, 122 | Vatican City and Italy (Lazio) |
| 15, 115 | A disputed area and India |
| 61013, 74 | Ilemi triangle and South Sudan |
| 40762, 6 | Ma'tan al-Sarra and Sudan |
| 40760, 40765 | Hala'ib triangle and Egypt |

### Geometry, names and levels

- **Invalid geometry:** 284 boundaries are invalid. Joining on codes is unaffected, but spatial operations need `make_valid` first.
- **Antimeridian:** 6 divisions span more than 180 degrees of longitude and may draw as stripes: Chukotskiy Okrug (Russia), Alaska (USA), Eastern and Northern (Fiji), and one each in Kiribati and Antarctica.
- **Placeholder names:** 101 divisions are named "Administrative unit not available".
- **No data at all:** 19 divisions are `no-data` for every hazard type, including both sets of Kosovo divisions.
