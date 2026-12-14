from typing import Any, cast

import pytest
import requests

from hazard_digest.config import Config
from hazard_digest.http import FetchError, HttpClient


class Response:
    def __init__(
        self,
        status: int = 200,
        body: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status
        self.headers = headers or {}
        self.body = body

    def json(self) -> Any:
        if self.body is None:
            raise ValueError("no JSON")
        return self.body


class Session:
    def __init__(self, *outcomes: Response | Exception) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> Response:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_client(
    *outcomes: Response | Exception, **settings: Any
) -> tuple[HttpClient, Session, list[float]]:
    session = Session(*outcomes)
    sleeps: list[float] = []
    config = Config(**{"delay_seconds": 0.5, "backoff_seconds": 1.0, **settings})
    client = HttpClient(
        config, session=cast(requests.Session, session), sleep=sleeps.append
    )
    return client, session, sleeps


def test_retries_then_succeeds() -> None:
    client, session, sleeps = make_client(
        Response(502), Response(404), requests.Timeout(), Response(body={"a": 1})
    )
    assert client.get_json("url") == {"a": 1}
    assert len(session.calls) == 4
    # pacing delay after every request, then a doubling backoff
    assert sleeps == [0.5, 1.0, 0.5, 2.0, 0.5, 4.0, 0.5]


def test_retries_exhausted() -> None:
    client, session, _ = make_client(*[Response(500)] * 3, max_attempts=3)
    with pytest.raises(FetchError, match="HTTP 500 after 3 attempts"):
        client.get_json("url")
    assert len(session.calls) == 3


def test_honors_retry_after_and_identifies_itself() -> None:
    client, session, sleeps = make_client(
        Response(429, headers={"Retry-After": "30"}), Response(body=[])
    )
    assert client.get_json("url") == []
    assert sleeps == [0.5, 30.0, 0.5]
    assert session.calls[0]["headers"] == {"User-Agent": "hazard-digest"}
    assert session.calls[0]["timeout"] == 60


def test_no_retry_on_client_error() -> None:
    client, session, _ = make_client(Response(400))
    with pytest.raises(FetchError, match="HTTP 400"):
        client.get_json("url")
    assert len(session.calls) == 1


def test_invalid_json() -> None:
    client, _, _ = make_client(Response())
    with pytest.raises(FetchError, match="not valid JSON"):
        client.get_json("url")
