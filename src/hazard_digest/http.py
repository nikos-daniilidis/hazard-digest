"""HTTP GET with timeout, pacing, retry and backoff."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import requests

from hazard_digest.config import Config

logger = logging.getLogger(__name__)

USER_AGENT = "hazard-digest"
# ThinkHazard! is reported to 404 intermittently on valid codes
_RETRY_STATUSES = {404, 429}


class FetchError(Exception):
    """A request failed for good."""


class Client(Protocol):
    """What a data source needs from an HTTP client.

    Both methods raise `FetchError` when the request fails.
    """

    def get_text(self, url: str) -> str: ...

    def get_json(self, url: str) -> Any: ...


class HttpClient:
    """HTTP client that paces its requests and retries transient failures.

    Safe to share between threads; each thread gets its own session.

    Args:
        config: Supplies the timeout, retry and pacing settings.
        session: Session to use for every thread, mainly for tests.
        sleep: Function used to wait, mainly for tests.
    """

    def __init__(
        self,
        config: Config,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._config = config
        self._session = session
        self._sleep = sleep
        self._local = threading.local()

    def get_text(self, url: str) -> str:
        """GET a URL and return the body as text.

        Args:
            url: Address to request.

        Returns:
            The decoded response body.

        Raises:
            FetchError: The request failed for good.
        """
        return self._get(url).text

    def get_json(self, url: str) -> Any:
        """GET a URL and decode the body as JSON.

        Args:
            url: Address to request.

        Returns:
            The decoded JSON value.

        Raises:
            FetchError: The request failed for good, or the body is not JSON.
                Invalid JSON is not retried.
        """
        response = self._get(url)
        try:
            return response.json()
        except ValueError as error:
            raise FetchError(f"{url}: response is not valid JSON") from error

    def _get(self, url: str) -> requests.Response:
        """GET with pacing and retries.

        Connection errors, timeouts, 404, 429 and 5xx are retried with a
        doubling backoff, extended to honor `Retry-After` on 429 and 503.
        Every attempt is followed by the pacing delay.

        Args:
            url: Address to request.

        Returns:
            A response with a 2xx status.

        Raises:
            FetchError: Another status or error, or no attempts left.
        """
        config = self._config
        for attempt in range(1, config.max_attempts + 1):
            retry_after = 0.0
            try:
                response = self._current_session().get(
                    url,
                    timeout=config.timeout_seconds,
                    headers={"User-Agent": USER_AGENT},
                )
            except (
                requests.ConnectionError,
                requests.Timeout,
                requests.exceptions.ChunkedEncodingError,
            ) as error:
                reason = type(error).__name__
                self._sleep(config.delay_seconds)
            except requests.RequestException as error:
                raise FetchError(f"{url}: {error}") from error
            else:
                self._sleep(config.delay_seconds)
                status = response.status_code
                if 200 <= status < 300:
                    return response
                reason = f"HTTP {status}"
                if status not in _RETRY_STATUSES and status < 500:
                    raise FetchError(f"{url}: {reason}")
                if status in (429, 503):
                    retry_after = _retry_after_seconds(response)

            if attempt < config.max_attempts:
                wait = max(config.backoff_seconds * 2 ** (attempt - 1), retry_after)
                logger.debug("%s: %s, retrying in %.1f s", url, reason, wait)
                self._sleep(wait)

        raise FetchError(f"{url}: {reason} after {config.max_attempts} attempts")

    def _current_session(self) -> requests.Session:
        """Return the injected session, or this thread's own."""
        if self._session is not None:
            return self._session
        if not hasattr(self._local, "session"):
            self._local.session = requests.Session()
        return self._local.session


def _retry_after_seconds(response: requests.Response) -> float:
    """Parse Retry-After, given either as seconds or as an HTTP date."""
    value = response.headers.get("Retry-After")
    if not value:
        return 0.0
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
        return max((when - datetime.now(timezone.utc)).total_seconds(), 0.0)
    except (TypeError, ValueError):
        return 0.0
