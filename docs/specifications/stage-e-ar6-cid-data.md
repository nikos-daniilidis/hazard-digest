# Stage E: IPCC AR6 climatic impact-driver projections

Adds the projected direction of change of climatic impact-drivers (CIDs) per region, from Table TS.5 of the IPCC AR6 WGI Technical Summary. Each group (E1, E2, E3) is one session.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Source | Table TS.5 in the Cambridge University Press open access version | Published under CC BY-NC-ND 4.0 |
| Acquisition | The table is transcribed once and committed; nothing is downloaded at run time | The table is a graphic in a published report and does not change |
| Location | `data/assets/`, not the package | Keeps non-MIT, non-commercial data out of the installed package |
| IPCC content | `ipcc_ar6_ts5_table.csv` holds only what the table shows, in the table's own wording | The licence does not allow sharing adapted material |
| Our content | Region codes and the EU Taxonomy mapping are separate files under CC BY 4.0 | Keeps the two licences apart |
| Scenario | No scenario column | The table is one combined assessment (mid-century, RCP4.5 / SSP2-4.5 / SRES A1B or above) |
| Left out | Arrows, asterisks and footnote numbers | Only projected change is in scope. The notice says they are missing |

## Files

Licences, disclaimer and citation are in [`data/assets/NOTICE.md`](../../data/assets/NOTICE.md). All files are UTF-8 CSV with a header row.

| File | Rows | Columns |
|---|---|---|
| `ipcc_ar6_ts5_table.csv` | 1602 | `Region`, `Continent / group`, `CID type`, `Climatic impact-driver`, `Category` |
| `ar6_region_codes.csv` | 63 | `region`, `ar6_code` |
| `cid_eu_taxonomy.csv` | 35 | `climatic_impact_driver`, `eu_taxonomy_hazard`, `eu_hazard_group` |

- 51 land regions have 30 drivers each, and 12 ocean regions have 6 each. `(Region, Climatic impact-driver)` is unique.
- `CID type` is empty for ocean regions, as the table gives them none.
- `Category` is one of: `High confidence of increase (or more)`, `Medium confidence of increase (or more)`, `Low confidence in direction of change`, `Medium confidence of decrease`, `High confidence of decrease`, `Not broadly relevant`.
- `ar6_code` is empty for 5 regions without an outline in `ar6_regions.geojson`.

## Sharing restriction

A map or merged table built from the IPCC file is likely adapted material, which CC BY-NC-ND 4.0 allows you to make but not to share. So outputs stay local (`outputs/` is gitignored) and none are committed or shown in the README, unless the IPCC gives written permission (copyright@ipcc.ch). This is our reading, not legal advice.

## Checklist

### E1. Data and disclaimers

- [x] Check the transcription against the PDF: all 1,602 category cells match (2026-12-16). Cells were classified by fill colour; region and driver names were also found in the PDF text
- [x] Split into the three files above
- [x] Licence notice, disclaimer and citation
- [x] README: data licences and the scope of the MIT licence

### E2. Loader

- [x] Read and validate the three files, with tests

Module `hazard_digest/sources/ar6_cid.py`, tests in `tests/test_ar6_cid.py`.

`load_ar6_cid(data_dir="data/assets")` returns a frozen dataclass of three DataFrames: `table`, `region_codes` and `taxonomy`.

- The loader does not merge the files, which keeps the IPCC content separate from ours. Users of the data join what they need.
- Each frame keeps its file's columns, row order and text. All values are strings, and empty cells are `""`, not `NaN`. Cells listing several hazards (`Heat wave; Heat stress`) are not split.
- The default path is relative to the working directory, like `hazard_digest.toml`, because the data is not part of the package.

A missing file raises `FileNotFoundError`. Each of these raises `ValueError`, naming the file and the offending values:

- columns differ from those under "Files";
- an unknown `Category`;
- an empty cell, other than `CID type`, `ar6_code`, `eu_taxonomy_hazard` and `eu_hazard_group`;
- a repeated `(Region, Climatic impact-driver)`, `region`, `climatic_impact_driver` or non-empty `ar6_code`;
- a region or driver name in one file that is missing from the file it matches;
- a region whose `CID type` is only partly empty, or that lacks a driver of its kind (land or ocean, told apart by the empty `CID type`);
- an `ar6_code` that is not in `ar6_regions.toml`.

Row counts are checked by a test on the committed files, not by the loader.

### E3. Maps

- [ ] Local map output only (see "Sharing restriction")
