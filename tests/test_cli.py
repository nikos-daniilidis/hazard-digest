import json
from pathlib import Path

import pytest
from conftest import FakeClient

from hazard_digest import cli
from hazard_digest.snapshots import list_snapshots
from hazard_digest.sources import thinkhazard
from hazard_digest.sources.thinkhazard_snapshot import load_thinkhazard

RECORD = Path("data/partial/thinkhazard")
SNAPSHOTS = Path("data/thinkhazard")


@pytest.fixture(autouse=True)
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: FakeClient) -> FakeClient:
    """Run in an empty directory, with the fake client behind HttpClient."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(thinkhazard, "HttpClient", lambda config: client)
    return client


def test_fetch_saves_and_clears(client: FakeClient, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["fetch"]) == 0
    assert len(list_snapshots(SNAPSHOTS)) == 1
    assert not RECORD.exists()
    assert "Saved snapshot" in capsys.readouterr().out
    assert len(load_thinkhazard().boundaries) == 3


def test_fetch_unchanged_also_clears(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["fetch"]) == 0
    assert cli.main(["fetch"]) == 0
    assert "No changes since" in capsys.readouterr().out
    assert len(list_snapshots(SNAPSHOTS)) == 1
    assert not RECORD.exists()


def test_fetch_incomplete(client: FakeClient) -> None:
    client.failing = {"en/report/1391.json"}
    assert cli.main(["fetch"]) == 1
    assert not SNAPSHOTS.exists()
    assert RECORD.exists()
    client.failing = set()
    assert cli.main(["fetch", "--update"]) == 0
    assert not RECORD.exists()


def incomplete(client: FakeClient) -> bytes:
    client.failing = {"en/report/1391.json"}
    assert cli.main(["fetch"]) == 1
    client.failing = set()
    client.requested.clear()
    return (RECORD / "manifest.json").read_bytes()


def test_stored_record_needs_a_flag(client: FakeClient, capsys: pytest.CaptureFixture[str]) -> None:
    manifest = incomplete(client)
    assert cli.main(["fetch"]) == 1
    assert client.requested == []
    assert (RECORD / "manifest.json").read_bytes() == manifest
    assert "--update" in capsys.readouterr().err

    Path("changed.toml").write_text('[thinkhazard]\ncountries = ["97"]\n')
    assert cli.main(["fetch", "--config", "changed.toml"]) == 1
    assert client.requested == []
    assert (RECORD / "manifest.json").read_bytes() == manifest


def test_fresh_discards_record(client: FakeClient) -> None:
    incomplete(client)
    assert cli.main(["fetch", "--fresh"]) == 0
    assert "en/report/1337.json" in client.requested


def test_update_and_fresh_conflict() -> None:
    assert cli.main(["fetch", "--update", "--fresh"]) == 2
    assert cli.main([]) == 2


def test_save_failure_keeps_record(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(cli, "save_thinkhazard", fail)
    assert cli.main(["fetch"]) == 1
    assert RECORD.exists()


def test_update_saves_completed_record(client: FakeClient, monkeypatch: pytest.MonkeyPatch) -> None:
    real = cli.save_thinkhazard
    calls: list[int] = []

    def fail_once(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
        if not calls:
            calls.append(1)
            raise OSError("disk full")
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(cli, "save_thinkhazard", fail_once)
    assert cli.main(["fetch"]) == 1
    client.requested.clear()
    assert cli.main(["fetch", "--update"]) == 0
    assert client.requested == []
    assert len(list_snapshots(SNAPSHOTS)) == 1


def test_fetch_hazard_types_subset_stores_all() -> None:
    Path("subset.toml").write_text('[thinkhazard]\nhazard_types = ["FL"]\n')
    assert cli.main(["fetch", "--config", "subset.toml"]) == 0
    assert len(load_thinkhazard().hazards) == 11


def test_interrupt(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "fetch_thinkhazard", interrupt)
    assert cli.main(["fetch"]) == 130


def test_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["list"]) == 0
    assert "No snapshots" in capsys.readouterr().out
    cli.main(["fetch"])
    capsys.readouterr()
    assert cli.main(["list"]) == 0
    line = capsys.readouterr().out.strip()
    assert "scope: all" in line and "divisions: 3" in line
    assert json.loads(next(SNAPSHOTS.iterdir()).joinpath("metadata.json").read_text())
