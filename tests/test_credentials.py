from pathlib import Path

import pytest

from hazard_digest.credentials import get_credential


def test_environment_beats_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nexport API_KEY="from-file"\n')
    monkeypatch.delenv("API_KEY", raising=False)
    assert get_credential("API_KEY", env_file) == "from-file"
    monkeypatch.setenv("API_KEY", "from-env")
    assert get_credential("API_KEY", env_file) == "from-env"


def test_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("API_KEY", raising=False)
    assert get_credential("API_KEY", tmp_path / ".env") is None
