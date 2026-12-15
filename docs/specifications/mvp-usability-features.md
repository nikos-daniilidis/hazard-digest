# MVP usability features

Small usability changes made after the MVP stages [A–D](hazard-digest-mvp-plan.md). Each group (U1, U2, …) is one session: implementation, tests, then tick its checkbox.

## U1. List hazards and regions from the command line

### Scope

The hazard vocabulary lives in `reference/hazards.toml` and is only visible by reading code or config. Add a `hazards` command that lists it, and give `hazards` and `regions` a `--source` option so the tool is not tied to ThinkHazard! (the only source today, and the default).

Out of scope: making `fetch`, `plot` or `list` source-generic; removing the global `HAZARD_TYPES` and `LEVELS` constants; listing hazard levels; `--json` output; renaming `list`.

### Decisions

| Topic | Decision | Reason |
|---|---|---|
| Commands | New `hazard-digest hazards [--source NAME]`. Existing `regions` gains `--source NAME`. `--source` defaults to `thinkhazard` | Matches the existing `regions` command. The default keeps current usage working while there is one source |
| Source registry | `SOURCE_VOCABULARIES` in `vocabulary.py`: source name to its TOML file. Only `thinkhazard` is registered. An unknown name raises `ValueError` listing the known names | One place to add a source. Not in `sources/`, because `vocabulary.py` must not import other `hazard_digest` modules |
| Hazards file | Rename `reference/hazards.toml` to `reference/thinkhazard_hazards.toml` (flat, so the `*.toml` package-data glob still matches). Update the references to it in the stage D spec | The file is ThinkHazard!-specific; the name should say so |
| Hazards function | `hazard_names(source: str = "thinkhazard")` takes the source. `HAZARD_TYPES` and `LEVELS` stay as they are | Existing callers do not change |
| Regions and `--source` | Regions are views and do not depend on the source. `--source` selects the regions the source has data for. For `thinkhazard` that is every plottable region, so the output is the same as today | Ocean regions are already excluded because ThinkHazard! has no data there. A later source may include them |
| Output | Tab separated, one entry per line, no header, as `regions` prints today: `hazards` prints `code<TAB>name`, in vocabulary order | Easy to read and to `cut`/`grep` |
| Errors | Unknown `--source`: message on stderr, exit code 1 (the existing `ValueError` path) | Same as other command errors |

### Changes

- `vocabulary.py`: add `SOURCE_VOCABULARIES`; make `hazard_names` and the private `_hazards` take the source; keep `level_names` and `no_data` on the default source.
- `cli.py`: add the `hazards` subparser and `_hazards()`; add `--source` to `regions`; update the module docstring to name the five commands.
- `regions.py`: `list_regions(source: str = "thinkhazard")` validates the name and returns the same list.
- `reference/hazards.toml` renamed as above.
- README: document the two commands.

### Tests

- `hazards` prints 11 lines, `FL<TAB>River flood` first, codes equal to `HAZARD_TYPES`.
- `hazards --source thinkhazard` equals the default; `--source nope` returns exit code 1 and names `thinkhazard` in the message.
- `regions --source thinkhazard` equals `regions`; unknown source returns exit code 1.
- All existing tests pass unchanged.

### Checklist

- [x] Vocabulary registry and file rename
- [x] `hazards` command and `--source` on `regions`
- [x] Tests
- [x] README and stage D spec references updated
