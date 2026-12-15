"""Versioned snapshots of downloaded data, independent of the data source.

A snapshot is a directory named by its UTC save time. It holds metadata.json,
the data files, and, if an earlier snapshot of the same scope exists,
changes.json. This module handles file names and bytes only.
"""

import hashlib
import json
import logging
import os
import shutil
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

FORMAT_VERSION = 1
METADATA_FILE = "metadata.json"
CHANGES_FILE = "changes.json"

Compare = Callable[[dict[str, bytes], dict[str, bytes]], dict[str, Any]]


class SnapshotError(Exception):
    """A snapshot is missing, unreadable or does not match its hashes."""


@dataclass(frozen=True)
class Snapshot:
    """A saved snapshot.

    Attributes:
        id: UTC save time, such as 20261215T093000Z.
        path: Directory of the snapshot.
        metadata: Parsed metadata.json.
    """

    id: str
    path: Path
    metadata: dict[str, Any]


@dataclass(frozen=True)
class SaveResult:
    """The outcome of a save.

    Attributes:
        snapshot: The new snapshot, or the unchanged latest one.
        created: Whether a snapshot was written.
        changes: Change report; None for a first snapshot or when unchanged.
    """

    snapshot: Snapshot
    created: bool
    changes: dict[str, Any] | None


def _file_hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def content_hash(files: Mapping[str, bytes]) -> str:
    """Hash a set of named files.

    Args:
        files: File name to content.

    Returns:
        SHA-256 of the sorted (name, file hash) pairs; it does not depend on
        the order of `files`.
    """
    pairs = sorted((name, _file_hash(data)) for name, data in files.items())
    return "sha256:" + hashlib.sha256(json.dumps(pairs).encode("utf-8")).hexdigest()


def save_snapshot(
    source_dir: str | Path,
    files: Mapping[str, bytes],
    source: str,
    scope: dict[str, Any],
    details: dict[str, Any],
    compare: Compare | None = None,
    now: datetime | None = None,
) -> SaveResult:
    """Save files as a new snapshot unless the latest one of the scope matches.

    Args:
        source_dir: Directory holding the source's snapshots.
        files: File name to content.
        source: Name of the data source.
        scope: What the data covers; only snapshots of equal scope are compared.
        details: Source-defined metadata; never hashed.
        compare: Builds the change report from the previous and new files.
        now: Save time; defaults to the current time.

    Returns:
        The snapshot and what happened.

    Raises:
        FileExistsError: A snapshot with the same id exists.
        SnapshotError: The previous snapshot does not match its hashes.
    """
    source_dir = Path(source_dir)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    new_hash = content_hash(files)

    previous = latest_snapshot(source_dir, scope)
    changes: dict[str, Any] | None = None
    if previous is not None:
        if previous.metadata["content_hash"] == new_hash:
            return SaveResult(previous, False, None)
        old_files = read_snapshot(previous)
        if compare is not None:
            changes = {"previous": previous.id, **compare(old_files, dict(files))}

    snapshot_id = now.strftime("%Y%m%dT%H%M%SZ")
    final = source_dir / snapshot_id
    if final.exists():
        raise FileExistsError(f"Snapshot {snapshot_id} already exists in {source_dir}")

    metadata = {
        "format_version": FORMAT_VERSION,
        "source": source,
        "saved_at": now.isoformat(),
        "scope": scope,
        "content_hash": new_hash,
        "files": {name: _file_hash(data) for name, data in sorted(files.items())},
        "details": details,
    }
    source_dir.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".tmp-", dir=source_dir))
    try:
        for name, data in files.items():
            (temporary / name).write_bytes(data)
        if changes is not None:
            _write_json(temporary / CHANGES_FILE, changes)
        _write_json(temporary / METADATA_FILE, metadata)
        if final.exists():
            raise FileExistsError(f"Snapshot {snapshot_id} already exists")
        os.rename(temporary, final)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return SaveResult(Snapshot(snapshot_id, final, metadata), True, changes)


def list_snapshots(source_dir: str | Path) -> list[Snapshot]:
    """List the readable snapshots, oldest first.

    Hidden (temporary) directories are ignored; unreadable ones are skipped
    with a warning.
    """
    source_dir = Path(source_dir)
    if not source_dir.is_dir():
        return []
    snapshots = []
    for path in sorted(source_dir.iterdir()):
        if path.name.startswith(".") or not path.is_dir():
            continue
        try:
            metadata = json.loads((path / METADATA_FILE).read_text(encoding="utf-8"))
            metadata["content_hash"], metadata["files"], metadata["scope"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            logger.warning("Skipping unreadable snapshot %s: %s", path, error)
            continue
        snapshots.append(Snapshot(path.name, path, metadata))
    return snapshots


def latest_snapshot(source_dir: str | Path, scope: dict[str, Any]) -> Snapshot | None:
    """The newest snapshot whose scope equals `scope`, or None."""
    matching = [s for s in list_snapshots(source_dir) if s.metadata["scope"] == scope]
    return matching[-1] if matching else None


def read_snapshot(snapshot: Snapshot) -> dict[str, bytes]:
    """Read the data files of a snapshot and verify their hashes.

    Raises:
        SnapshotError: A file is missing, or a hash does not match.
    """
    files: dict[str, bytes] = {}
    for name, expected in snapshot.metadata["files"].items():
        try:
            data = (snapshot.path / name).read_bytes()
        except OSError as error:
            raise SnapshotError(f"Snapshot {snapshot.id}: cannot read {name}") from error
        if _file_hash(data) != expected:
            raise SnapshotError(f"Snapshot {snapshot.id}: {name} was modified")
        files[name] = data
    if content_hash(files) != snapshot.metadata["content_hash"]:
        raise SnapshotError(f"Snapshot {snapshot.id}: content hash does not match")
    return files


def _write_json(file: Path, payload: Any) -> None:
    file.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
