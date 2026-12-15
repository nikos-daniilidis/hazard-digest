"""Static vocabularies read from the TOML files in `hazard_digest/reference`.

This module must not import other `hazard_digest` modules: `config` and
`processing` read their constants from here.
"""

import tomllib
from functools import cache
from importlib import resources
from typing import Any


@cache
def load_reference(name: str) -> dict[str, Any]:
    """Parse one TOML file from the `reference` package data."""
    text = resources.files("hazard_digest.reference").joinpath(name).read_text("utf-8")
    return tomllib.loads(text)


def _hazards() -> dict[str, Any]:
    return load_reference("hazards.toml")


def hazard_names() -> dict[str, str]:
    """Hazard code to display name, in the order of the vocabulary file."""
    return {code: entry["name"] for code, entry in _hazards()["hazard"].items()}


def level_names() -> dict[str, str]:
    """Hazard level code to display name, lowest level first."""
    return {code: entry["name"] for code, entry in _hazards()["level"].items()}


def no_data() -> tuple[str, str]:
    """The code that marks missing hazard data and its display label."""
    entry = _hazards()["no-data"]
    return entry["code"], entry["name"]


HAZARD_TYPES: tuple[str, ...] = tuple(hazard_names())
LEVELS: tuple[str, ...] = tuple(level_names())
