"""Load the IPCC AR6 climatic impact-driver (CID) projections of `data/assets`.

The data is not part of the package; its licences are in `data/assets/NOTICE.md`.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas

from hazard_digest.vocabulary import load_reference

DEFAULT_DATA_DIR = Path("data/assets")
TABLE_FILE = "ipcc_ar6_ts5_table.csv"
REGION_CODES_FILE = "ar6_region_codes.csv"
TAXONOMY_FILE = "cid_eu_taxonomy.csv"

CATEGORIES = (
    "High confidence of increase (or more)",
    "Medium confidence of increase (or more)",
    "Low confidence in direction of change",
    "Medium confidence of decrease",
    "High confidence of decrease",
    "Not broadly relevant",
)

_REGION = "Region"
_CID_TYPE = "CID type"
_DRIVER = "Climatic impact-driver"
_TABLE_COLUMNS = [_REGION, "Continent / group", _CID_TYPE, _DRIVER, "Category"]
_REGION_CODE_COLUMNS = ["region", "ar6_code"]
_TAXONOMY_COLUMNS = ["climatic_impact_driver", "eu_taxonomy_hazard", "eu_hazard_group"]


@dataclass(frozen=True)
class Ar6CidData:
    """The three files, each as read: all strings, empty cells as `""`.

    Attributes:
        table: Table TS.5, one row per region and climatic impact-driver.
        region_codes: AR6 acronym of each region name in `table`.
        taxonomy: EU Taxonomy hazards of each climatic impact-driver.
    """

    table: pandas.DataFrame
    region_codes: pandas.DataFrame
    taxonomy: pandas.DataFrame


def _fail(file: str, problem: str, values: Iterable[object]) -> None:
    """Raise `ValueError` if there are offending values."""
    found = list(dict.fromkeys(values))
    if found:
        shown = ", ".join(repr(v) for v in found[:5])
        more = f" and {len(found) - 5} more" if len(found) > 5 else ""
        raise ValueError(f"{file}: {problem}: {shown}{more}")


def _read(path: Path, columns: list[str], required: list[str]) -> pandas.DataFrame:
    """Read one CSV as strings and check its columns and required cells."""
    table = pandas.read_csv(path, encoding="utf-8", dtype=str, keep_default_na=False)
    if list(table.columns) != columns:
        raise ValueError(f"{path.name}: expected columns {columns}, got {list(table.columns)}")
    for column in required:
        # line numbers as in an editor: the header is line 1
        _fail(path.name, f"empty {column!r} on line", (table.index[table[column] == ""] + 2))
    return table


def _check_unique(file: str, table: pandas.DataFrame, columns: list[str]) -> None:
    repeated = table[table.duplicated(columns)]
    _fail(file, f"repeated {columns}", repeated[columns].itertuples(index=False, name=None))


def _check_same_names(
    file: str, names: "pandas.Series[str]", other_file: str, other: "pandas.Series[str]"
) -> None:
    _fail(other_file, f"missing names found in {file}", names[~names.isin(other)])
    _fail(file, f"missing names found in {other_file}", other[~other.isin(names)])


def _check_complete(table: pandas.DataFrame) -> None:
    """Check that every region has all the drivers of its kind, land or ocean."""
    ocean = table[_CID_TYPE] == ""
    per_region = ocean.groupby(table[_REGION], sort=False)
    mixed = per_region.any() & ~per_region.all()
    _fail(TABLE_FILE, f"{_CID_TYPE!r} only partly empty for region", mixed[mixed].index)
    for kind in (table[~ocean], table[ocean]):
        drivers = set(kind[_DRIVER])
        for region, rows in kind.groupby(_REGION, sort=False):
            _fail(TABLE_FILE, f"region {region!r} lacks drivers", sorted(drivers - set(rows[_DRIVER])))


def load_ar6_cid(data_dir: str | Path = DEFAULT_DATA_DIR) -> Ar6CidData:
    """Read and validate the Table TS.5 transcription and its two companion files.

    The files are not merged, which keeps IPCC content apart from ours.

    Args:
        data_dir: Folder with the three files. The default is relative to the
            working directory.

    Returns:
        The three tables, with the columns, row order and text of the files.

    Raises:
        FileNotFoundError: A file is missing.
        ValueError: A file is invalid or the files do not match each other.
    """
    folder = Path(data_dir)
    table = _read(folder / TABLE_FILE, _TABLE_COLUMNS, [c for c in _TABLE_COLUMNS if c != _CID_TYPE])
    codes = _read(folder / REGION_CODES_FILE, _REGION_CODE_COLUMNS, ["region"])
    taxonomy = _read(folder / TAXONOMY_FILE, _TAXONOMY_COLUMNS, ["climatic_impact_driver"])

    _fail(TABLE_FILE, "unknown Category", table.loc[~table["Category"].isin(CATEGORIES), "Category"])
    _check_unique(TABLE_FILE, table, [_REGION, _DRIVER])
    _check_unique(REGION_CODES_FILE, codes, ["region"])
    _check_unique(REGION_CODES_FILE, codes[codes["ar6_code"] != ""], ["ar6_code"])
    _check_unique(TAXONOMY_FILE, taxonomy, ["climatic_impact_driver"])

    _check_same_names(TABLE_FILE, table[_REGION], REGION_CODES_FILE, codes["region"])
    _check_same_names(
        TABLE_FILE, table[_DRIVER], TAXONOMY_FILE, taxonomy["climatic_impact_driver"]
    )
    _check_complete(table)

    known = load_reference("ar6_regions.toml")["region"]
    _fail(
        REGION_CODES_FILE,
        "ar6_code not in ar6_regions.toml",
        (code for code in codes["ar6_code"] if code and code not in known),
    )
    return Ar6CidData(table=table, region_codes=codes, taxonomy=taxonomy)
