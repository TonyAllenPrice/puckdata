"""Base class for league data providers.

Bundles the pieces every provider needs: settings, the SQLite cache (with
``use_cache=False`` live mode), per-resource rate-limit resolution, and the
``_cached`` helper that routes fetches through cache -> offline -> network.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, ClassVar

from puckdata.config import Settings
from puckdata.config import settings as get_settings
from puckdata.core.cache import Cache
from puckdata.core.errors import OfflineCacheMiss


class Provider:
    """Shared plumbing for league providers (cache, rate limits, offline)."""

    LEAGUE: ClassVar[str] = ""
    # Built-in minimum seconds between requests, per resource name.
    DEFAULT_MIN_INTERVAL: ClassVar[dict[str, float]] = {}

    def __init__(
        self,
        settings: Settings | None = None,
        cache: Cache | None = None,
        default_min_interval: dict[str, float] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        if cache is not None:
            self.cache = cache
        elif self.settings.use_cache:
            self.cache = Cache(self.settings)
        else:
            self.cache = None  # created lazily if use_cache is enabled later
        self._default_min_interval = default_min_interval or type(self).DEFAULT_MIN_INTERVAL

    # -- cached fetch helper -------------------------------------------------

    def _min_interval(self, resource: str) -> float | None:
        """Resolve the request interval for a resource.

        User config (``rate_limits``) wins, then built-in defaults, then the
        global ``min_request_interval``. A global interval <= 0 disables all
        throttling.
        """
        if resource in self.settings.rate_limits:
            return self.settings.rate_limits[resource]
        if self.settings.min_request_interval <= 0:
            return None
        return self._default_min_interval.get(resource)

    def _cached(
        self,
        resource: str,
        params: dict[str, Any],
        ttl: float | None,
        fetcher: Callable[[float | None], Any],
    ) -> Any:
        store = self._store() if self.settings.use_cache else None
        if store is not None:
            entry = store.get(self.LEAGUE, resource, params, ttl)
            if entry is not None:
                return entry.payload
        if self.settings.offline:
            if store is None:
                raise OfflineCacheMiss("offline=True requires use_cache=True")
            return store.require(self.LEAGUE, resource, params, ttl).payload
        payload = fetcher(self._min_interval(resource))
        if store is not None:
            store.set(self.LEAGUE, resource, params, payload, ttl, source=self._source(resource))
        return payload

    def _store(self) -> Cache:
        """Lazily create the SQLite cache (skipped entirely when use_cache=False)."""
        if self.cache is None:
            self.cache = Cache(self.settings)
        return self.cache

    @classmethod
    def _source(cls, resource: str) -> str | None:
        """Upstream host label stored with cache entries; override per provider."""
        return None
