# Stage B: Data Storage and Versioning

Implementation plan for group B of [hazard-digest-mvp-plan.md](hazard-digest-mvp-plan.md). The MVP plan says what to build; this document says how.

## Scope

Stage B saves a complete download from [stage A](stage-a-data-download.md) as a versioned snapshot, reports what changed since the previous one, loads snapshots back, and adds the `fetch` and `list` commands.

Out of scope: joining hazards to boundaries, repairing geometry and ordering levels (stage C), plotting (stage D), a command to compare two arbitrary snapshots, and deleting old snapshots.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Layout | One tree per source; boundaries and hazard CSVs in the same snapshot | A snapshot is always consistent. It is about 7.7 MB (6.3 MB boundaries), so duplication is cheap |
| Snapshot id | UTC save time, `20261215T093000Z` | Sorts as text and has no colons |
| Scope of a snapshot | Its country list; empty means all | A test run must not be compared with, or stand in for, a full run |
| Hazard types | Every snapshot stores all 11; `hazard_types` filters on load | Stored responses already hold all types, so history never has gaps |
| Change report | Summary printed, full list in `changes.json` in the new snapshot | |
| Commands | `fetch` and `list` | |
| Stored downloads | `fetch` discards one only with `--fresh` | A forgotten flag must not throw away a 40-minute download |

## Layout

```
data/thinkhazard/
  20261215T093000Z/
    metadata.json
    boundaries.geojson
    hazard_level_FL.csv        # one per hazard type, 11 in all
    ...
    changes.json               # only if there was a previous snapshot of the same scope
```

### metadata.json

```json
{
  "format_version": 1,
  "source": "thinkhazard",
  "saved_at": "2026-12-15T09:30:00+00:00",
  "scope": {"countries": []},   # sorted
  "content_hash": "sha256:...",
  "files": {"boundaries.geojson": "sha256:...", "hazard_level_FL.csv": "sha256:..."},
  "details": {
    "download_started_at": "2026-12-14T12:38:00+00:00",
    "base_url": "https://www.thinkhazard.org",
    "hazard_types": ["FL", "..."],
    "extra_country_codes": ["105", "176", "91"],
    "country_count": 287,
    "request_count": 3743,
    "division_count": 3442
  }
}
```

`details` is defined by the source and is never hashed. A resumed download can be saved long after it began, so both times are recorded.

## File formats

The files must be **canonical**: the same data always gives the same bytes, so the hash of the files is the hash of the data.

- **All files:** UTF-8, `\n` line endings, rows and features sorted by `(division_code, country_code)` as strings.
- **CSV:** columns `division_code, division_name, country_code, country_name, hazard_level`.
- **GeoJSON:** `FeatureCollection` in EPSG:4326, one feature per line, the four division columns as string properties, coordinates rounded to 6 decimals pointwise (no repair or simplification). Null geometry stays `null`. Invalid geometry is stored as received.
- **Reading back:** every column is read as a string, and no value is read as missing (`keep_default_na=False`), so code `0` and a name such as `NA` survive.

Rounding applies to what is stored. Loaded coordinates therefore differ from freshly fetched ones by less than 1e-6 degrees.

## Saving

1. Serialise the data into `{file name: bytes}` and hash each file. `content_hash` is the SHA-256 of the sorted `(name, file hash)` pairs.
2. Find the latest snapshot **with the same scope**.
3. If its `content_hash` matches, write nothing and return it.
4. Otherwise, if there is a previous snapshot, verify its files and build the change report.
5. Write everything into a hidden temporary directory (`.tmp-*`) inside `data/<source>/`, then rename it to the snapshot id. A failed save leaves no snapshot behind.

Only the latest snapshot of the scope is compared. Data that reverts to an older state gets a new snapshot, because it is a new event.

If the snapshot id already exists (two saves in one second), saving raises and nothing is overwritten.

## Change report

Divisions are matched on `(country_code, division_code)`. Both sides are compared in their stored form, so rounding cannot show up as a change.

```json
{
  "previous": "20261215T093000Z",
  "added": [{"country_code": "...", "division_code": "...", "division_name": "..."}],
  "removed": [],
  "renamed": [{"...": "...", "old": {"division_name": "..."}, "new": {"division_name": "..."}}],
  "level_changes": [{"...": "...", "hazard_type": "FL", "old": "LOW", "new": "MED"}],
  "boundaries_changed": []
}
```

- `renamed` covers division and country names, so a name change never produces an unexplained new snapshot.
- `boundaries_changed` lists divisions whose stored geometry differs, including to or from null.
- Added and removed divisions are not repeated in the other lists.

The printed summary gives the count in each category, level changes per hazard type, and the path of `changes.json`.

## Loading

`load_thinkhazard` returns the stage A `ThinkHazardData`.

- With no snapshot id, it takes the latest **all-country** snapshot. Pass `countries` to get the latest snapshot of another scope.
- With a snapshot id, it loads that one whatever its scope.
- `hazard_types` limits which CSVs are loaded.
- File hashes are verified; a mismatch raises.
- No matching snapshot raises, with a message naming the `fetch` command.

`source_info` is rebuilt from `details`, with `countries` taken from `scope` and `hazard_types` set to the types actually loaded (not the 11 stored), plus `snapshot_id`, which stage D uses to annotate plots.

## Commands

Installed as `hazard-digest` through `[project.scripts]`. Run from the repository root, like stage A.

### `hazard-digest fetch [--update | --fresh] [--config PATH]`

A stored partial record holds a download that is incomplete, or complete but not yet saved. What `fetch` does with it:

| Flag | Stored record | No stored record |
|---|---|---|
| none | Refuses: exit 1, nothing requested or changed. Prints when the download started and names both flags | Downloads |
| `--update` | Resumes it | Downloads (stage A logs that there was nothing to update) |
| `--fresh` | Discards it and downloads everything | Downloads |

`--update` and `--fresh` cannot be combined. The check is in the CLI and tests only for the record's manifest, so it also applies when the config has changed since the record was started. `fetch_thinkhazard` itself is unchanged.

Steps:

1. Load the config and set `hazard_types` to all 11 for the download. Stage A does not compare this setting when resuming, so an existing partial record stays usable.
2. Call `fetch_thinkhazard`.
3. If incomplete, print what is missing, suggest `fetch --update`, and save nothing.
4. Save the snapshot.
5. Call `record.clear()`, both when a snapshot was written and when nothing changed.
6. Print either the new snapshot (and change summary) or "no changes since `<id>`".

### `hazard-digest list`

Prints one line per snapshot, oldest first: id, scope (`all` or the country codes), number of divisions, and download start time. An unreadable snapshot directory is skipped with a warning. With no snapshots it says so.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Saved, unchanged, or listed |
| 1 | Download incomplete, or an error (printed without a traceback) |
| 2 | Bad arguments |
| 130 | Interrupted; stored responses are kept |

## Module layout

```
src/hazard_digest/
  snapshots.py                  # generic: hash, save, list, read
  cli.py                        # argparse: fetch, list
  sources/
    thinkhazard_snapshot.py     # ThinkHazard!: serialise, load, compare
tests/
  test_snapshots.py
  test_thinkhazard_snapshot.py
  test_cli.py
```

`snapshots.py` knows nothing about ThinkHazard!: it handles file names and bytes. A new source adds its own serialise, load and compare functions.

## Function overview

| Module | Function | Does |
|---|---|---|
| `snapshots` | `content_hash(files) -> str` | Hash of a set of named files |
| `snapshots` | `save_snapshot(source_dir, files, source, scope, details, compare=None, now=None) -> SaveResult` | Dedup, change report, atomic write. `compare(old_files, new_files)` supplies the report |
| `snapshots` | `list_snapshots(source_dir) -> list[Snapshot]` | All readable snapshots, oldest first |
| `snapshots` | `latest_snapshot(source_dir, scope) -> Snapshot \| None` | Newest with that scope |
| `snapshots` | `read_snapshot(snapshot) -> dict[str, bytes]` | Reads the data files and verifies their hashes |
| `thinkhazard_snapshot` | `serialise(data) -> dict[str, bytes]` | Canonical files; requires all 11 types |
| `thinkhazard_snapshot` | `compare(old_files, new_files) -> dict` | The change report |
| `thinkhazard_snapshot` | `summarise(changes) -> str` | The printed summary |
| `thinkhazard_snapshot` | `save_thinkhazard(data, download_started_at, data_dir=Path("data"), now=None) -> SaveResult` | Saves a complete download |
| `thinkhazard_snapshot` | `load_thinkhazard(data_dir=Path("data"), snapshot_id=None, countries=(), hazard_types=HAZARD_TYPES) -> ThinkHazardData` | Loads a snapshot |
| `sources.partial` | `PartialRecord.exists(path) -> bool` | Whether a record is stored (added to the stage A class) |
| `cli` | `main(argv=None) -> int` | Entry point; returns the exit code |

```python
@dataclass(frozen=True)
class Snapshot:
    id: str
    path: Path
    metadata: dict[str, Any]

@dataclass(frozen=True)
class SaveResult:
    snapshot: Snapshot        # the new one, or the unchanged latest
    created: bool
    changes: dict | None      # None for a first snapshot or when unchanged
```

## Tests

Offline, using the stage A fake client and fixtures, with data directories under `./tmp`.

| Test | Checks |
|---|---|
| Hash | Independent of dictionary order; changes with a file's name or content |
| First save | Directory, all files and metadata written; no `changes.json` |
| Identical re-download | No new directory; `created` is false |
| Changed data | New complete directory; the old one is untouched |
| Revert | Data equal to an older, not the latest, snapshot is saved again |
| Scope | A Greece run is not compared with a full run, and the reverse; default load ignores it |
| Failed write | No snapshot and no listed leftovers |
| Id collision | Raises; the existing snapshot is intact |
| Canonical files | Shuffled input gives the same bytes; sub-6-decimal noise does not change the hash |
| Round trip | Save, load, serialise again gives identical bytes; code `0`, name `NA`, non-ASCII names and null geometry survive |
| Load | Latest by default; by id; by `countries`; `hazard_types` filter; CRS 4326 |
| Load errors | Unknown id, no snapshot, and a modified file all raise |
| Change report | Added, removed, renamed, level change, boundary change (including to null), each on its own; summary counts match |
| List | Oldest first; corrupt and temporary directories skipped; empty |
| `fetch` | Saves and clears the record; unchanged also clears it |
| `fetch` incomplete | Exit 1, nothing saved, record kept |
| `fetch` with a stored record | Without a flag: exit 1, no requests, record unchanged, also after a config change |
| `fetch --fresh` | Discards the record and downloads everything |
| `--update --fresh` | Exit 2 |
| `fetch` save failure | Exit 1, record kept |
| `fetch --update` | Saves from a completed record without network requests |
| `fetch` hazard types | A config with a subset still stores all 11 |

## Project setup

- `pyproject.toml`: add `[project.scripts] hazard-digest = "hazard_digest.cli:main"`.
- `.gitignore`: `data/thinkhazard/` is already listed; remove `data/boundaries/`.
- `README.md`: replace the Python snippet with the `fetch` and `list` commands and describe the snapshot layout.
- No new dependencies.

## Done when

- The functions above exist, and offline tests and mypy pass.
- The first real snapshot is created from the stored full download with `fetch --update`, after checking that plain `fetch` refuses and leaves the stored download in place.
- Running `fetch --update` cannot be repeated after the record is cleared, so dedup on real data is checked by saving the loaded snapshot again: no new directory.
- Division count (3,442) and snapshot size are recorded here.
- Group B checkboxes are updated in the MVP plan.

## Handoff to stage C

- Get data with `load_thinkhazard()`; do not read snapshot files directly.
- Levels load as plain strings. Stage C makes them an ordered categorical.
- The geometry quirks in the [stage A appendix](stage-a-data-download.md#appendix-data-findings-from-the-first-full-run) are stored unchanged.

## Results of the first real run

- Plain `fetch` refused (exit 1) and left the stored download (3,442 level responses) untouched.
- `fetch --update` saved snapshot `20261215T074943Z` from the stored download without network requests, in about 1.5 s, and cleared the record.
- Division count: 3,442 (287 countries, 3,743 requests); no null geometries. Snapshot size: 7.3 MB on disk.
- Saving the loaded snapshot again created no new directory, and serialising it gave bytes identical to the stored files.
