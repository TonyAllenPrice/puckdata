"""Local player-name index for name-based search.

Maps normalized player names to ids/teams/seasons per league. Rows are
persisted in the same SQLite database as the response cache (``players``
table) when ``use_cache`` is enabled; otherwise the index lives in memory
for the process lifetime (live mode writes nothing to disk).

Name normalization strips accents and punctuation and lowercases, so
"Stützle", "Stutzle", and "STUTZLE" all match.
"""

from __future__ import annotations

import re
import sqlite3
import threading
import unicodedata
from pathlib import Path
from typing import Any

from puckdata.config import Settings
from puckdata.config import settings as get_settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    league TEXT NOT NULL,
    player_id INTEGER NOT NULL,
    season INTEGER NOT NULL,
    team TEXT NOT NULL,
    position TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    norm_name TEXT NOT NULL,
    norm_first TEXT NOT NULL,
    norm_last TEXT NOT NULL,
    PRIMARY KEY (league, player_id, season, team)
);
CREATE INDEX IF NOT EXISTS idx_players_season ON players(league, season);
"""

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_name(name: str) -> tuple[str, str, str]:
    """Normalize a player name for matching.

    Returns ``(norm_name, norm_first, norm_last)``: lowercase, accents
    stripped, punctuation collapsed to single spaces. The first whitespace-
    separated token is treated as the first name and the rest as the last
    name.
    """
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    tokens = _NON_ALNUM.sub(" ", ascii_only.lower()).split()
    return (
        " ".join(tokens),
        tokens[0] if tokens else "",
        " ".join(tokens[1:]),
    )


class PlayerIndex:
    """Name -> player index for one or more leagues/seasons.

    Providers upsert rows as ``{"player_id", "name", "team", "position"}``
    dicts per ``(league, season)``; ``rows()`` returns them back with
    normalized name fields for filtering.
    """

    def __init__(self, settings: Settings | None = None, db_path: Path | None = None):
        """Open the index. Uses SQLite when ``use_cache`` is on, memory otherwise."""
        self.settings = settings or get_settings()
        self._db_path = db_path or self.settings.cache_dir / "puckdata.db"
        self._local = threading.local()
        # (league, season) -> rows, used only when use_cache=False.
        self._mem: dict[tuple[str, int], list[dict[str, Any]]] = {}
        if self.persist:
            self._conn().executescript(_SCHEMA)

    @property
    def persist(self) -> bool:
        """Whether rows are written to SQLite (follows ``use_cache`` live)."""
        return self.settings.use_cache

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self._db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return conn

    # -- writes ----------------------------------------------------------------

    def upsert(self, league: str, season: int, rows: list[dict[str, Any]]) -> None:
        """Insert or replace index rows for a ``(league, season)`` pair.

        Each row needs ``player_id``, ``name``, ``team`` (abbrevs, possibly
        comma-joined), and ``position``. Normalized name fields are computed
        here.
        """
        entries = []
        for r in rows:
            norm_name, norm_first, norm_last = normalize_name(r["name"])
            entries.append(
                (
                    league,
                    int(r["player_id"]),
                    season,
                    r.get("team", ""),
                    r.get("position", ""),
                    r["name"],
                    norm_name,
                    norm_first,
                    norm_last,
                )
            )
        if self.persist:
            with self._conn() as conn:
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO players
                        (league, player_id, season, team, position, name,
                         norm_name, norm_first, norm_last)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    entries,
                )
        else:
            key = (league, season)
            new_keys = {(e[1], e[3]) for e in entries}
            kept = [
                row
                for row in self._mem.get(key, [])
                if (row["player_id"], row["team"]) not in new_keys
            ]
            self._mem[key] = kept + [
                {
                    "league": e[0],
                    "player_id": e[1],
                    "season": e[2],
                    "team": e[3],
                    "position": e[4],
                    "name": e[5],
                    "norm_name": e[6],
                    "norm_first": e[7],
                    "norm_last": e[8],
                }
                for e in entries
            ]

    # -- reads -----------------------------------------------------------------

    def has_season(self, league: str, season: int) -> bool:
        """Whether a ``(league, season)`` pair has been indexed."""
        if self.persist:
            row = (
                self._conn()
                .execute(
                    "SELECT 1 FROM players WHERE league = ? AND season = ? LIMIT 1",
                    (league, season),
                )
                .fetchone()
            )
            return row is not None
        return bool(self._mem.get((league, season)))

    def seasons(self, league: str) -> set[int]:
        """All seasons that have been indexed for a league."""
        if self.persist:
            rows = (
                self._conn()
                .execute("SELECT DISTINCT season FROM players WHERE league = ?", (league,))
                .fetchall()
            )
            return {r["season"] for r in rows}
        return {s for lg, s in self._mem if lg == league}

    def rows(self, league: str, season: int | None = None) -> list[dict[str, Any]]:
        """All index rows for a league (optionally one season)."""
        if self.persist:
            if season is None:
                cur = self._conn().execute("SELECT * FROM players WHERE league = ?", (league,))
            else:
                cur = self._conn().execute(
                    "SELECT * FROM players WHERE league = ? AND season = ?",
                    (league, season),
                )
            return [dict(r) for r in cur.fetchall()]
        out: list[dict[str, Any]] = []
        for (lg, s), rows in self._mem.items():
            if lg == league and (season is None or s == season):
                out.extend(rows)
        return out
