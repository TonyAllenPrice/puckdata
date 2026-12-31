"""Rate-limited HTTP client built on httpx.

One client per upstream host. Enforces a minimum interval between requests,
retries transient failures (429, 5xx, transport errors) with exponential
backoff, and honors Retry-After when present.
"""

from __future__ import annotations

import random
import time
from typing import Any

import httpx

from puckdata import config as _config
from puckdata.config import Settings
from puckdata.core.errors import FetchError


class HttpClient:
    def __init__(
        self,
        base_url: str,
        settings: Settings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.settings = settings or _config.settings()
        self._client = client or httpx.Client(
            base_url=self.base_url,
            timeout=self.settings.timeout,
            headers={"User-Agent": self.settings.user_agent},
            follow_redirects=True,
        )
        # Last request time per throttle bucket (bucketed by interval value, so
        # a slow live-score poll doesn't delay faster resources on this host).
        self._last_request: dict[float, float] = {}

    def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        min_interval: float | None = None,
    ) -> Any:
        """GET ``path`` and return the decoded JSON body."""
        response = self._request("GET", path, params=params, min_interval=min_interval)
        try:
            return response.json()
        except ValueError as exc:
            raise FetchError(f"Non-JSON response from {response.url}: {exc}") from exc

    def get_bytes(
        self, path: str, params: dict[str, Any] | None = None, min_interval: float | None = None
    ) -> bytes:
        """GET ``path`` and return the raw response body."""
        return self._request("GET", path, params=params, min_interval=min_interval).content

    def _request(
        self, method: str, path: str, min_interval: float | None = None, **kwargs: Any
    ) -> httpx.Response:
        if self.settings.offline:
            raise FetchError("puckdata is in offline mode; cannot fetch from network")

        attempts = self.settings.retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            self._throttle(min_interval)
            try:
                response = self._client.request(method, path, **kwargs)
            except httpx.TransportError as exc:
                last_exc = exc
                self._sleep_before_retry(attempt, None)
                continue

            if response.status_code == 429 or response.status_code >= 500:
                last_exc = FetchError(f"{response.status_code} from {response.url}")
                self._sleep_before_retry(attempt, response)
                continue
            if response.status_code >= 400:
                raise FetchError(
                    f"{response.status_code} from {response.url}: {response.text[:500]}"
                )
            return response

        raise FetchError(
            f"Request to {self.base_url}{path} failed after {attempts} attempts"
        ) from last_exc

    def _throttle(self, min_interval: float | None = None) -> None:
        interval = self.settings.min_request_interval if min_interval is None else min_interval
        if interval <= 0:
            return
        last = self._last_request.get(interval, 0.0)
        elapsed = time.monotonic() - last
        if elapsed < interval:
            time.sleep(interval - elapsed)
        self._last_request[interval] = time.monotonic()

    def _sleep_before_retry(self, attempt: int, response: httpx.Response | None) -> None:
        if attempt >= self.settings.retries:
            return
        delay = self._retry_after(response) or min(2**attempt * 1.0, 30.0)
        time.sleep(delay + random.uniform(0, 0.5))

    @staticmethod
    def _retry_after(response: httpx.Response | None) -> float | None:
        if response is None:
            return None
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            return None
