from pathlib import Path

import pytest

from hazard_digest.config import HAZARD_TYPES, Config, load_config


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_defaults_without_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config = load_config()
    assert config == Config()
    assert config.hazard_types == HAZARD_TYPES
    assert len(HAZARD_TYPES) == 11


def test_committed_file_matches_defaults() -> None:
    path = Path(__file__).parent.parent / "hazard_digest.toml"
    assert load_config(path) == Config()


def test_override_subset(tmp_path: Path) -> None:
    path = write(tmp_path, '[thinkhazard]\nhazard_types = ["FL"]\ncountries = ["97"]\n')
    config = load_config(path)
    assert config.hazard_types == ("FL",)
    assert config.countries == ("97",)
    assert config.max_attempts == 5


@pytest.mark.parametrize(
    "text",
    [
        '[thinkhazard]\nhazard_types = ["XX"]\n',
        "[thinkhazard]\nhazard_types = []\n",
        "[thinkhazard]\ncountries = [97]\n",
        "[thinkhazard]\nhazards = []\n",
        "[https]\ntimeout_seconds = 1\n",
        "[http]\nmax_workers = 0\n",
        "[http]\ndelay_seconds = -1\n",
    ],
)
def test_invalid(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValueError):
        load_config(write(tmp_path, text))
