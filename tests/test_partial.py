from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from hazard_digest.config import Config
from hazard_digest.sources.partial import PartialRecord


def test_save_load_resume_clear(tmp_path: Path) -> None:
    path = tmp_path / "record"
    record = PartialRecord.start(path, Config(), ["97"])
    assert record.load("levels", "1337") is None
    record.save("levels", "1337", [1])

    resumed = PartialRecord.resume(path, Config(hazard_types=("FL",)))
    assert resumed is not None
    assert resumed.country_codes == ["97"]
    assert resumed.load("levels", "1337") == [1]
    assert not list(path.rglob("*.tmp"))

    resumed.clear()
    assert not path.exists()
    assert PartialRecord.resume(path, Config()) is None


@pytest.mark.parametrize(
    "change",
    [{"base_url": "http://x"}, {"countries": ("97",)}, {"extra_country_codes": ()}],
)
def test_resume_rejects_changed_config(tmp_path: Path, change: dict[str, Any]) -> None:
    PartialRecord.start(tmp_path, Config(), ["97"])
    with pytest.raises(ValueError, match="Cannot resume"):
        PartialRecord.resume(tmp_path, replace(Config(), **change))


def test_start_discards_earlier_record(tmp_path: Path) -> None:
    PartialRecord.start(tmp_path, Config(), ["97"]).save("levels", "1", [1])
    assert PartialRecord.start(tmp_path, Config(), ["97"]).load("levels", "1") is None


def test_never_deletes_an_unrelated_directory(tmp_path: Path) -> None:
    (tmp_path / "keep.txt").write_text("keep")
    with pytest.raises(ValueError, match="not deleting"):
        PartialRecord.start(tmp_path, Config(), [])
    assert (tmp_path / "keep.txt").exists()
