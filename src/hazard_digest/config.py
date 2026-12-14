"""Load the TOML configuration into a dataclass."""

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("hazard_digest.toml")
HAZARD_TYPES = ("FL", "UF", "CF", "EQ", "LS", "TS", "VA", "CY", "DG", "EH", "WF")

_SECTIONS = {
    "thinkhazard": ("base_url", "hazard_types", "countries", "extra_country_codes"),
    "http": (
        "timeout_seconds",
        "max_attempts",
        "backoff_seconds",
        "max_workers",
        "delay_seconds",
        "max_consecutive_failures",
    ),
}
_POSITIVE_INTS = ("max_attempts", "max_workers", "max_consecutive_failures")
_NUMBERS = ("timeout_seconds", "backoff_seconds", "delay_seconds")


@dataclass(frozen=True)
class Config:
    """Settings for the download, one field per config file key.

    Attributes:
        base_url: Root URL of ThinkHazard!, without a trailing slash.
        hazard_types: Hazard types to include in the output.
        countries: Country codes to download; empty means all.
        extra_country_codes: Countries that the sitemap rule misses.
        timeout_seconds: Time limit for one HTTP request.
        max_attempts: Tries per request before giving up.
        backoff_seconds: Wait before the first retry; doubles each time.
        max_workers: Number of concurrent requests.
        delay_seconds: Pause each worker takes after a request.
        max_consecutive_failures: Failed requests in a row that stop the run.
    """

    base_url: str = "https://www.thinkhazard.org"
    hazard_types: tuple[str, ...] = HAZARD_TYPES
    countries: tuple[str, ...] = ()  # empty means all
    extra_country_codes: tuple[str, ...] = ("105", "176", "91")
    timeout_seconds: float = 60
    max_attempts: int = 5
    backoff_seconds: float = 1.0
    max_workers: int = 2
    delay_seconds: float = 1.0
    max_consecutive_failures: int = 20


def load_config(path: str | Path | None = None) -> Config:
    """Read the config file.

    A missing file or missing keys fall back to defaults. A missing file that
    was asked for by path is also logged as a warning.

    Args:
        path: Config file to read. Defaults to `hazard_digest.toml` in the
            working directory.

    Returns:
        The validated configuration.

    Raises:
        ValueError: A section, key or value is invalid, or the file is not
            valid TOML.
    """
    config_path = DEFAULT_CONFIG_PATH if path is None else Path(path)
    if not config_path.is_file():
        if path is not None:
            logger.warning("Config file %s not found; using defaults", config_path)
        return Config()

    with config_path.open("rb") as file:
        document = tomllib.load(file)

    values = {}
    for section, table in document.items():
        if section not in _SECTIONS or not isinstance(table, dict):
            raise ValueError(f"Unknown config section or key: {section!r}")
        for key, value in table.items():
            if key not in _SECTIONS[section]:
                raise ValueError(f"Unknown config key: [{section}] {key}")
            values[key] = _validate(key, value)
    return Config(**values)


def _validate(key: str, value: Any) -> Any:
    """Check one config value and return it in the form `Config` stores."""
    if key == "base_url":
        if not isinstance(value, str) or not value:
            raise ValueError("base_url must be a non-empty string")
        return value.rstrip("/")

    if key in ("hazard_types", "countries", "extra_country_codes"):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{key} must be a list of strings")
        if key == "hazard_types":
            unknown = sorted(set(value) - set(HAZARD_TYPES))
            if unknown:
                raise ValueError(f"Unknown hazard types: {', '.join(unknown)}")
            if not value:
                raise ValueError("hazard_types must not be empty")
        return tuple(dict.fromkeys(value))

    # bool is a subclass of int, so reject it explicitly
    if key in _POSITIVE_INTS:
        if type(value) is not int or value < 1:
            raise ValueError(f"{key} must be a positive integer")
    elif key in _NUMBERS:
        if type(value) not in (int, float) or value < 0:
            raise ValueError(f"{key} must be a non-negative number")
    return value
