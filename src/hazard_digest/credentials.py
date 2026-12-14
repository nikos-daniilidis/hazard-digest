"""Credential lookup shared by all data sources."""

import os
from pathlib import Path


def get_credential(name: str, env_file: str | Path = ".env") -> str | None:
    """Look up a credential.

    Args:
        name: Variable name.
        env_file: File of `NAME=value` lines, read only when the environment
            variable is unset or empty.

    Returns:
        The value, or None if it is absent or empty.
    """
    value = os.environ.get(name)
    if value:
        return value

    path = Path(env_file)
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ").lstrip()
        if not line or line.startswith("#"):
            continue
        key, separator, raw = line.partition("=")
        if separator and key.strip() == name:
            raw = raw.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
                raw = raw[1:-1]
            return raw or None
    return None
