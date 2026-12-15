"""Partial download record, used to resume an incomplete ThinkHazard! download.

Layout: manifest.json plus one file per successful response.
"""

import json
import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from hazard_digest.config import Config

logger = logging.getLogger(__name__)

_KINDS = {"countries": ".geojson", "geometries": ".geojson", "levels": ".json"}
_MANIFEST = "manifest.json"


class PartialRecord:
    """The responses stored by a download that may need resuming.

    Use `start` or `resume` rather than the constructor.

    Args:
        path: Directory of the record.
        manifest: Settings and country list the download was started with.
    """

    def __init__(self, path: Path, manifest: dict[str, Any]) -> None:
        self.path = path
        self.manifest = manifest

    @classmethod
    def start(
        cls, path: str | Path, config: Config, country_codes: list[str]
    ) -> "PartialRecord":
        """Discard any earlier record and write a new manifest.

        Args:
            path: Directory of the record.
            config: Configuration of the new download.
            country_codes: Countries the new download covers.

        Returns:
            The new, empty record.

        Raises:
            ValueError: `path` is a non-empty directory that is not a record.
        """
        path = Path(path)
        if (path / _MANIFEST).is_file():
            logger.warning("Discarding the earlier partial download in %s", path)
        _delete(path)
        manifest = {
            **_settings(config),
            # recorded for information; resuming does not compare it
            "hazard_types": list(config.hazard_types),
            "country_codes": list(country_codes),
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        path.mkdir(parents=True, exist_ok=True)
        _write_json(path / _MANIFEST, manifest)
        return cls(path, manifest)

    @classmethod
    def resume(cls, path: str | Path, config: Config) -> "PartialRecord | None":
        """Open an existing record.

        Args:
            path: Directory of the record.
            config: Configuration of the resuming run. `hazard_types` may
                differ from the original; the base URL and country settings
                may not.

        Returns:
            The record, or None if there is none.

        Raises:
            ValueError: The configuration changed, or the manifest is not
                valid JSON.
        """
        path = Path(path)
        if not (path / _MANIFEST).is_file():
            return None
        manifest = json.loads((path / _MANIFEST).read_text(encoding="utf-8"))
        changed = [
            key
            for key, value in _settings(config).items()
            if manifest.get(key) != value
        ]
        if changed:
            raise ValueError(
                f"Cannot resume: {', '.join(changed)} changed since the partial "
                f"download in {path} was started. Restore the configuration, or "
                "start a new download."
            )
        return cls(path, manifest)

    @staticmethod
    def exists(path: str | Path) -> bool:
        """Whether a record (a manifest) is stored in `path`."""
        return (Path(path) / _MANIFEST).is_file()

    @property
    def country_codes(self) -> list[str]:
        return list(self.manifest["country_codes"])

    @property
    def started_at(self) -> datetime:
        return datetime.fromisoformat(self.manifest["started_at"])

    def load(self, kind: str, code: str) -> Any:
        """Read a stored response.

        Args:
            kind: One of "countries", "geometries" or "levels".
            code: Division code.

        Returns:
            The decoded JSON, or None if it is not stored or is unreadable.

        Raises:
            ValueError: `code` is not a number.
        """
        file = self._file(kind, code)
        if not file.is_file():
            return None
        try:
            return json.loads(file.read_text(encoding="utf-8"))
        except ValueError:
            logger.warning("Ignoring unreadable file %s", file)
            return None

    def save(self, kind: str, code: str, payload: Any) -> None:
        """Atomically write a response.

        Args:
            kind: One of "countries", "geometries" or "levels".
            code: Division code.
            payload: JSON-serializable response.

        Raises:
            ValueError: `code` is not a number.
        """
        file = self._file(kind, code)
        file.parent.mkdir(parents=True, exist_ok=True)
        _write_json(file, payload)

    def clear(self) -> None:
        """Delete the record.

        Raises:
            ValueError: The directory is not empty and is not a record.
        """
        _delete(self.path)

    def _file(self, kind: str, code: str) -> Path:
        """Path of a response, rejecting codes that are unsafe in a path."""
        if not code.isdigit():
            raise ValueError(f"Invalid division code: {code!r}")
        return self.path / kind / f"{code}{_KINDS[kind]}"


def _settings(config: Config) -> dict[str, Any]:
    """The settings that must not change between a download and its update."""
    return {
        "base_url": config.base_url,
        "countries": sorted(config.countries),
        "extra_country_codes": sorted(config.extra_country_codes),
    }


def _write_json(file: Path, payload: Any) -> None:
    """Write atomically: a reader sees the old file or the complete new one."""
    handle, temporary = tempfile.mkstemp(dir=file.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream)
        os.replace(temporary, file)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _delete(path: Path) -> None:
    """Delete a record, refusing to delete a directory that is not one."""
    if not path.exists() or not any(path.iterdir()):
        return
    if not (path / _MANIFEST).is_file():
        raise ValueError(f"{path} is not a partial download record; not deleting it")
    # The manifest goes last, so an interrupted delete can be repeated
    for kind in _KINDS:
        if (path / kind).exists():
            shutil.rmtree(path / kind)
    (path / _MANIFEST).unlink()
    if not any(path.iterdir()):
        path.rmdir()
