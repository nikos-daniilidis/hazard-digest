import copy
import json
from pathlib import Path
from typing import Any

import pytest

from hazard_digest.config import Config
from hazard_digest.http import FetchError

FIXTURES = Path(__file__).parent / "fixtures" / "thinkhazard"
BASE_URL = Config().base_url


def pytest_configure(config: pytest.Config) -> None:
    # Project convention: temporary files live in ./tmp. pytest empties basetemp.
    if config.option.basetemp is None:
        tmp = config.rootpath / "tmp"
        tmp.mkdir(exist_ok=True)
        config.option.basetemp = tmp / "pytest"


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def feature(code: str, name: str, geometry: bool = True) -> dict[str, Any]:
    x = 1000.0 * int(code)
    polygon = {
        "type": "Polygon",
        "coordinates": [[[x, 0], [x + 1000, 0], [x + 1000, 1000], [x, 0]]],
    }
    return {
        "type": "Feature",
        "properties": {"code": int(code), "name": name},
        "geometry": polygon if geometry else None,
    }


def collection(*features: dict[str, Any]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


class FakeClient:
    """Serves responses by URL path; `failing` paths raise FetchError."""

    def __init__(self, responses: dict[str, Any]) -> None:
        self.responses = responses
        self.failing: set[str] = set()
        self.requested: list[str] = []

    def _get(self, url: str) -> Any:
        path = url.removeprefix(BASE_URL + "/")
        self.requested.append(path)
        if path in self.failing or path not in self.responses:
            raise FetchError(f"{url}: simulated failure")
        return copy.deepcopy(self.responses[path])

    get_json = _get
    get_text = _get


@pytest.fixture
def client() -> FakeClient:
    """Greece (2 divisions), Guinea-Bissau (1) and code 0 (none)."""
    report = load_fixture("report.json")
    sitemap = (FIXTURES / "sitemap.xml").read_text()
    responses = {
        "sitemap.xml": sitemap,
        "en/report/0.geojson": collection(feature("0", "Sovereign Base Areas")),
        "en/report/97.geojson": load_fixture("97.geojson"),
        "en/report/105.geojson": collection(
            feature("105", "Guinea-Bissau"), feature("1391", "Quinara")
        ),
    }
    for code in ("106", "181", "182"):
        responses[f"en/report/{code}.geojson"] = collection(
            feature(code, f"Country {code}")
        )
    for code in ("1337", "1343", "1391"):
        responses[f"en/report/{code}.json"] = report
    return FakeClient(responses)


@pytest.fixture
def config() -> Config:
    return Config(max_workers=2)
