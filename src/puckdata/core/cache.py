"""Local SQLite cache for puckdata.

Entries are keyed by a deterministic hash of (league, resource, normalized
params). ``ttl=None`` caches permanently (final/historical data);
``ttl=<seconds>`` caches with an expiration. In offline mode, expired entries
are still served rather than raising — callers can check ``CacheEntry.stale``.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from puckdata.config import Settings
from puckdata.config import settings as get_settings
from puckdata.core.errors import OfflineCacheMiss

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    key TEXT PRIMARY KEY,
    league TEXT NOT NULL,
    resource TEXT NOT NULL,
    params TEXT NOT NULL,
    payload TEXT NOT NULL,
    source TEXT,
    fetched_at REAL NOT NULL,
    expires_at REAL
);
CREATE INDEX IF NOT EXISTS idx_entries_resource ON entries(league, resource);
"""

# TTLs (seconds) by data freshness category.
TTL_PERMANENT = None  # final/historical data
TTL_HOURLY = 3600.0
TTL_DAILY = 86400.0
TTL_LIVE = 300.0  # scores/schedules during game days


@dataclass
class CacheEntry:
    payload: Any
    fetched_at: float
    stale: bool
    cache_hit: bool = True


def make_key(league: str, resource: str, params: dict[str, Any]) -> str:
    """Deterministic cache key for a (league, resource, params) triple."""
    canonical = json.dumps(
        {"league": league, "resource": resource, "params": params},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class Cache:
    def __init__(self, settings: Settings | None = None, db_path: Path | None = None):
        """Open (or create) the SQLite cache database."""
        self.settings = settings or get_settings()
        self.db_path = db_path or self.settings.cache_dir / "puckdata.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return conn

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    def get(
        self,
        league: str,
        resource: str,
        params: dict[str, Any],
        ttl: float | None,
    ) -> CacheEntry | None:
        """Return a fresh cached entry, or None if missing/expired (online)."""
        key = make_key(league, resource, params)
        row = (
            self._conn()
            .execute("SELECT payload, fetched_at, expires_at FROM entries WHERE key = ?", (key,))
            .fetchone()
        )
        if row is None:
            return None

        now = time.time()
        stale = row["expires_at"] is not None and now > row["expires_at"]
        if stale and not self.settings.offline:
            return None
        # Offline mode serves stale data rather than missing.
        return CacheEntry(
            payload=json.loads(row["payload"]),
            fetched_at=row["fetched_at"],
            stale=stale,
        )

    def require(
        self,
        league: str,
        resource: str,
        params: dict[str, Any],
        ttl: float | None,
    ) -> CacheEntry:
        """Like get(), but raises OfflineCacheMiss in offline mode on a miss."""
        entry = self.get(league, resource, params, ttl)
        if entry is None:
            raise OfflineCacheMiss(
                f"No cached data for {league}/{resource} {params} and offline mode is on"
            )
        return entry

    def set(
        self,
        league: str,
        resource: str,
        params: dict[str, Any],
        payload: Any,
        ttl: float | None,
        source: str | None = None,
    ) -> None:
        """Store ``payload`` under the deterministic key for these arguments.

        ``ttl=None`` caches permanently; otherwise the entry expires ``ttl``
        seconds after ``fetched_at``.
        """
        key = make_key(league, resource, params)
        now = time.time()
        expires_at = None if ttl is None else now + ttl
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO entries (key, league, resource, params, payload, source,
                                     fetched_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    payload=excluded.payload,
                    source=excluded.source,
                    fetched_at=excluded.fetched_at,
                    expires_at=excluded.expires_at
                """,
                (
                    key,
                    league,
                    resource,
                    json.dumps(params, sort_keys=True, default=str),
                    json.dumps(payload, default=str),
                    source,
                    now,
                    expires_at,
                ),
            )

    def clear(self, league: str | None = None) -> int:
        """Delete cached entries (all leagues, or one league). Returns count."""
        if league is None:
            cur = self._conn().execute("DELETE FROM entries")
        else:
            cur = self._conn().execute("DELETE FROM entries WHERE league = ?", (league,))
        return cur.rowcount
