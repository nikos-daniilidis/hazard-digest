import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from hazard_digest.snapshots import (
    SnapshotError,
    content_hash,
    latest_snapshot,
    list_snapshots,
    read_snapshot,
    save_snapshot,
)

T0 = datetime(2026, 12, 15, 9, 30, tzinfo=timezone.utc)
ALL: dict[str, Any] = {"countries": []}
GREECE: dict[str, Any] = {"countries": ["97"]}


def save(
    root: Path, files: dict[str, bytes], seconds: int = 0, scope: dict[str, Any] = ALL, **kw: Any
):  # type: ignore[no-untyped-def]
    return save_snapshot(
        root, files, "test", scope, {}, now=T0 + timedelta(seconds=seconds), **kw
    )


def test_hash() -> None:
    a = {"x": b"1", "y": b"2"}
    assert content_hash(a) == content_hash({"y": b"2", "x": b"1"})
    assert content_hash(a) != content_hash({"x": b"1", "z": b"2"})
    assert content_hash(a) != content_hash({"x": b"1", "y": b"3"})


def test_first_save(tmp_path: Path) -> None:
    result = save(tmp_path, {"a.txt": b"hi"})
    assert result.created and result.changes is None
    assert result.snapshot.id == "20261215T093000Z"
    directory = tmp_path / result.snapshot.id
    assert sorted(p.name for p in directory.iterdir()) == ["a.txt", "metadata.json"]
    metadata = json.loads((directory / "metadata.json").read_text())
    assert metadata["format_version"] == 1
    assert metadata["content_hash"] == content_hash({"a.txt": b"hi"})


def test_identical_redownload(tmp_path: Path) -> None:
    first = save(tmp_path, {"a": b"1"})
    again = save(tmp_path, {"a": b"1"}, seconds=5)
    assert not again.created and again.snapshot.id == first.snapshot.id
    assert len(list_snapshots(tmp_path)) == 1


def test_changed_data_and_compare(tmp_path: Path) -> None:
    first = save(tmp_path, {"a": b"1"})
    before = (first.snapshot.path / "a").read_bytes()
    second = save(
        tmp_path, {"a": b"2"}, seconds=5, compare=lambda o, n: {"old": o["a"].decode()}
    )
    assert second.created and second.changes == {"previous": first.snapshot.id, "old": "1"}
    assert (second.snapshot.path / "changes.json").is_file()
    assert (first.snapshot.path / "a").read_bytes() == before
    assert not (first.snapshot.path / "changes.json").exists()


def test_revert_is_saved_again(tmp_path: Path) -> None:
    save(tmp_path, {"a": b"1"})
    save(tmp_path, {"a": b"2"}, seconds=1)
    third = save(tmp_path, {"a": b"1"}, seconds=2)
    assert third.created
    assert len(list_snapshots(tmp_path)) == 3


def test_scope(tmp_path: Path) -> None:
    save(tmp_path, {"a": b"1"})
    greece = save(tmp_path, {"a": b"2"}, seconds=1, scope=GREECE, compare=lambda o, n: {})
    assert greece.created and greece.changes is None
    back = save(tmp_path, {"a": b"1"}, seconds=2)
    assert not back.created
    latest = latest_snapshot(tmp_path, GREECE)
    assert latest is not None and latest.id == greece.snapshot.id


def test_failed_write_leaves_nothing(tmp_path: Path) -> None:
    def boom(old: dict[str, bytes], new: dict[str, bytes]) -> dict[str, Any]:
        return {"bad": {1, 2}}  # not JSON serialisable

    save(tmp_path, {"a": b"1"})
    with pytest.raises(TypeError):
        save(tmp_path, {"a": b"2"}, seconds=1, compare=boom)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["20261215T093000Z"]


def test_id_collision(tmp_path: Path) -> None:
    first = save(tmp_path, {"a": b"1"})
    with pytest.raises(FileExistsError):
        save(tmp_path, {"a": b"2"})
    assert read_snapshot(first.snapshot) == {"a": b"1"}
    assert [p.name for p in tmp_path.iterdir()] == [first.snapshot.id]


def test_read_detects_modification(tmp_path: Path) -> None:
    snapshot = save(tmp_path, {"a": b"1"}).snapshot
    (snapshot.path / "a").write_bytes(b"2")
    with pytest.raises(SnapshotError, match="modified"):
        read_snapshot(snapshot)


def test_list(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert list_snapshots(tmp_path / "missing") == []
    save(tmp_path, {"a": b"2"}, seconds=9)
    save(tmp_path, {"a": b"1"}, seconds=1)
    (tmp_path / ".tmp-leftover").mkdir()
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "metadata.json").write_text("{not json")
    (tmp_path / "empty").mkdir()
    ids = [s.id for s in list_snapshots(tmp_path)]
    assert ids == ["20261215T093001Z", "20261215T093009Z"]
    assert "broken" in caplog.text
