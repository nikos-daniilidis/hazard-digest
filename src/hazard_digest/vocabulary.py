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


DEFAULT_SOURCE = "thinkhazard"
# Source name to the reference file holding its hazard vocabulary.
SOURCE_VOCABULARIES: dict[str, str] = {
    DEFAULT_SOURCE: "thinkhazard_hazards.toml",
    "ar6": "ar6_hazards.toml",
}
# Sources with data for ocean regions.
OCEAN_SOURCES = frozenset({"ar6"})


def check_source(source: str) -> str:
    """Return `source` if it is registered.

    Raises:
        ValueError: If the source is unknown; the message lists the known ones.
    """
    if source not in SOURCE_VOCABULARIES:
        known = ", ".join(sorted(SOURCE_VOCABULARIES))
        raise ValueError(f"Unknown source {source!r}. Known sources: {known}")
    return source


def _hazards(source: str = DEFAULT_SOURCE) -> dict[str, Any]:
    return load_reference(SOURCE_VOCABULARIES[check_source(source)])


def hazard_names(source: str = DEFAULT_SOURCE) -> dict[str, str]:
    """Hazard code to display name, in the order of the vocabulary file.

    Raises:
        ValueError: If the source is unknown.
    """
    return {code: entry["name"] for code, entry in _hazards(source)["hazard"].items()}


def level_names() -> dict[str, str]:
    """Hazard level code to display name, lowest level first."""
    return {code: entry["name"] for code, entry in _hazards()["level"].items()}


def no_data() -> tuple[str, str]:
    """The code that marks missing hazard data and its display label."""
    entry = _hazards()["no-data"]
    return entry["code"], entry["name"]


HAZARD_TYPES: tuple[str, ...] = tuple(hazard_names())
LEVELS: tuple[str, ...] = tuple(level_names())


def hazard_matches(first: str, second: str) -> dict[str, str]:
    """Hazards of `first` that have a match in `second`.

    Args:
        first: Source whose codes are the keys.
        second: Source whose default code for the same concept is the value.

    Returns:
        `{first code: second code}`, in the hazard order of `first`.

    Raises:
        ValueError: If a source is unknown.
    """
    check_source(first)
    check_source(second)
    found = {
        code: entry[second][0]
        for entry in load_reference("hazard_matches.toml")["match"]
        for code in entry[first]
    }
    return {code: found[code] for code in hazard_names(first) if code in found}
