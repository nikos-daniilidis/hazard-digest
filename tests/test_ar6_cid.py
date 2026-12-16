import shutil
from pathlib import Path

import pytest

from hazard_digest.sources.ar6_cid import (
    CATEGORIES,
    REGION_CODES_FILE,
    TABLE_FILE,
    TAXONOMY_FILE,
    load_ar6_cid,
)

ASSETS = Path(__file__).parents[1] / "data" / "assets"
FIRST_ROW = "North Africa,Africa,Heat and Cold,Mean air temperature,High confidence of increase (or more)\n"


@pytest.fixture
def assets(tmp_path: Path) -> Path:
    for name in (TABLE_FILE, REGION_CODES_FILE, TAXONOMY_FILE):
        shutil.copy(ASSETS / name, tmp_path / name)
    return tmp_path


def edit(folder: Path, name: str, old: str, new: str) -> None:
    text = (folder / name).read_text("utf-8")
    assert old in text
    (folder / name).write_text(text.replace(old, new, 1), "utf-8")


def test_committed_files_load() -> None:
    data = load_ar6_cid(ASSETS)

    assert (len(data.table), len(data.region_codes), len(data.taxonomy)) == (1602, 63, 35)
    per_region = data.table.groupby("Region").size()
    assert per_region.value_counts().to_dict() == {30: 51, 6: 12}
    assert set(data.table["Category"]) == set(CATEGORIES)


def test_empty_cells_are_empty_strings() -> None:
    data = load_ar6_cid(ASSETS)

    for frame in (data.table, data.region_codes, data.taxonomy):
        assert not frame.isna().any().any()
    assert (data.region_codes["ar6_code"] == "").sum() == 5
    assert (data.table["CID type"] == "").sum() == 72


@pytest.mark.parametrize(
    ("name", "old", "new", "message"),
    [
        (TABLE_FILE, "CID type", "Type", "expected columns"),
        (TABLE_FILE, "High confidence of increase (or more)", "Likely", "unknown Category: 'Likely'"),
        (TABLE_FILE, ",Africa,", ",,", "empty 'Continent / group' on line: 2"),
        (TABLE_FILE, FIRST_ROW, FIRST_ROW * 2, "repeated"),
        (TABLE_FILE, FIRST_ROW, "", "'North Africa' lacks drivers: 'Mean air temperature'"),
        (TABLE_FILE, "Heat and Cold,Mean air", ",Mean air", "only partly empty"),
        (REGION_CODES_FILE, "Sahara,SAH", "Sahra,SAH", "missing names"),
        (REGION_CODES_FILE, "Sahara,SAH\n", "Sahara,SAH\nAtlantis,\n", "Atlantis"),
        (REGION_CODES_FILE, "Sahara,SAH", "Sahara,WAF", "repeated.*'WAF'"),
        (REGION_CODES_FILE, "Sahara,SAH", "Sahara,XXX", "not in ar6_regions.toml: 'XXX'"),
        (TAXONOMY_FILE, "Cold spell,", "Cold snap,", "missing names"),
        (TAXONOMY_FILE, "Cold spell,", "Frost,", "repeated"),
    ],
)
def test_invalid_files_are_rejected(
    assets: Path, name: str, old: str, new: str, message: str
) -> None:
    edit(assets, name, old, new)

    with pytest.raises(ValueError, match=message):
        load_ar6_cid(assets)


def test_missing_file(assets: Path) -> None:
    (assets / TAXONOMY_FILE).unlink()

    with pytest.raises(FileNotFoundError):
        load_ar6_cid(assets)
