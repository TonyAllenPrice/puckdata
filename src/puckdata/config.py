"""User-configurable settings for puckdata.

All configuration is optional: defaults are sensible and the cache lives in
``~/.cache/puckdata`` (override with ``PUCKDATA_CACHE_DIR`` or
``puckdata.configure(...)``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    cache_dir: Path = field(
        default_factory=lambda: Path(
            os.environ.get("PUCKDATA_CACHE_DIR", Path.home() / ".cache" / "puckdata")
        )
    )
    # Minimum seconds between HTTP requests to any single host.
    min_request_interval: float = 1.0
    # Per-resource overrides, keyed by provider resource name (e.g. "score",
    # "standings", "club-schedule-season"). Values are minimum seconds between
    # requests for that resource; they fall back to min_request_interval.
    rate_limits: dict[str, float] = field(default_factory=dict)
    # Total request timeout in seconds.
    timeout: float = 30.0
    retries: int = 3
    user_agent: str = "puckdata/0.1 (https://github.com; hockey data library)"
    # When True, never hit the network; serve whatever is cached.
    offline: bool = False
    # When False, skip the local cache entirely: every call fetches live and
    # nothing is written to disk. Incompatible with offline=True.
    use_cache: bool = True


_current = Settings()


def settings() -> Settings:
    """Return the current global settings."""
    return _current


def update(**kwargs: object) -> Settings:
    """Update global settings in place so existing clients see the change."""
    for key, value in kwargs.items():
        if not hasattr(_current, key):
            raise TypeError(f"Unknown setting: {key!r}")
        setattr(_current, key, value)
    _current.cache_dir.mkdir(parents=True, exist_ok=True)
    return _current


def reset() -> Settings:
    """Restore factory-default settings (in place, so clients see it)."""
    fresh = Settings()
    for f in fresh.__dataclass_fields__:
        setattr(_current, f, getattr(fresh, f))
    return _current
