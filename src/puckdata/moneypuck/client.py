"""MoneyPuck data provider (NHL advanced metrics).

Source: https://moneypuck.com — public CSV downloads under
``/moneypuck/playerData/seasonSummary/{season}/{regular|playoffs}/{skaters|goalies}.csv``.

MoneyPuck data is free for non-commercial use with attribution; see
https://moneypuck.com/about. ``playerId`` values match NHL player ids, so rows
join directly to ``puckdata.nhl`` stats. Rows are never matched by name
(upstream strips non-ASCII characters).
"""

from __future__ import annotations

import csv
import io
from typing import Any

from puckdata.config import Settings
from puckdata.core.cache import TTL_HOURLY, TTL_PERMANENT, Cache
from puckdata.core.http import HttpClient
from puckdata.core.models import ModelList, MoneyPuckGoalieStats, MoneyPuckSkaterStats
from puckdata.core.provider import Provider
from puckdata.core.seasons import current_season_start

BASE = "https://moneypuck.com"
LEAGUE = "MONEYPUCK"

# Season-summary CSVs are large (~1-2 MB each); be polite to the host.
DEFAULT_MIN_INTERVAL: dict[str, float] = {"season-summary": 5.0}

_SITUATIONS = {"all", "5on5", "4on5", "5on4", "other"}

_POSITION_CODES: dict[str, list[str]] = {
    "c": ["C"],
    "center": ["C"],
    "centre": ["C"],
    "l": ["L"],
    "lw": ["L"],
    "left": ["L"],
    "r": ["R"],
    "rw": ["R"],
    "right": ["R"],
    "d": ["D"],
    "defense": ["D"],
    "defenseman": ["D"],
    "defenceman": ["D"],
    "f": ["C", "L", "R"],
    "forward": ["C", "L", "R"],
    "skater": ["C", "L", "R", "D"],
}


def _f(v: Any) -> float | None:
    """Parse a CSV cell to float; empty/missing becomes None."""
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _i(v: Any) -> int:
    """Parse a CSV cell to int; empty/missing becomes 0."""
    f = _f(v)
    return int(f) if f is not None else 0


class MoneyPuckClient(Provider):
    """Client for MoneyPuck's public NHL data downloads."""

    LEAGUE = "MONEYPUCK"

    def __init__(
        self,
        settings: Settings | None = None,
        cache: Cache | None = None,
        http: HttpClient | None = None,
    ) -> None:
        super().__init__(settings, cache, default_min_interval=DEFAULT_MIN_INTERVAL)
        self.http = http or HttpClient(BASE, self.settings)

    # -- public API ----------------------------------------------------------

    def skater_stats(
        self,
        season: int | None = None,
        team: str | None = None,
        position: str | None = None,
        playoffs: bool = False,
        situation: str = "all",
    ) -> ModelList[MoneyPuckSkaterStats]:
        """Advanced skater stats for a season.

        ``season`` is the season's start year (e.g. ``2025`` for 2025-26);
        defaults to the current season. ``playoffs=True`` fetches playoff
        stats instead of regular season. ``situation`` selects the game-state
        split: ``"all"`` (default), ``"5on5"``, ``"4on5"``, ``"5on4"``, or
        ``"other"``. ``team`` filters by NHL triCode; ``position`` accepts
        C/L/R/D, F/forward, or "skater".

        Returns a ``ModelList`` of ``MoneyPuckSkaterStats`` sorted by points.
        """
        season_start = season if season is not None else current_season_start()
        rows = self._season_rows("skaters", season, playoffs)
        codes = self._position_codes(position) if position else None
        out = [
            self._to_skater_stats(r, season_start)
            for r in rows
            if r.get("situation") == situation
            and (team is None or r.get("team", "").upper() == team.upper())
            and (codes is None or r.get("position") in codes)
        ]
        out.sort(key=lambda s: (-s.points, s.player_id))
        return ModelList(out)

    def goalie_stats(
        self,
        season: int | None = None,
        team: str | None = None,
        playoffs: bool = False,
        situation: str = "all",
    ) -> ModelList[MoneyPuckGoalieStats]:
        """Advanced goalie stats for a season.

        Same ``season``/``playoffs``/``situation``/``team`` semantics as
        ``skater_stats``. Returns a ``ModelList`` of ``MoneyPuckGoalieStats``
        sorted by shots against.
        """
        season_start = season if season is not None else current_season_start()
        rows = self._season_rows("goalies", season, playoffs)
        out = [
            self._to_goalie_stats(r, season_start)
            for r in rows
            if r.get("situation") == situation
            and (team is None or r.get("team", "").upper() == team.upper())
        ]
        out.sort(key=lambda g: (-g.shots_against, g.player_id))
        return ModelList(out)

    # -- fetching ------------------------------------------------------------

    def _season_rows(self, kind: str, season: int | None, playoffs: bool) -> list[dict[str, str]]:
        """All rows (every situation) for a season/kind CSV, parsed from cache."""
        season_start = season if season is not None else current_season_start()
        csv_text = self._cached(
            "season-summary",
            {"season": season_start, "playoffs": playoffs, "kind": kind},
            self._season_ttl(season_start),
            lambda iv: self.http.get_bytes(
                f"/moneypuck/playerData/seasonSummary/{season_start}/"
                f"{'playoffs' if playoffs else 'regular'}/{kind}.csv",
                min_interval=iv,
            ).decode("utf-8-sig"),
        )
        return list(csv.DictReader(io.StringIO(csv_text)))

    @staticmethod
    def _season_ttl(season_start: int) -> float | None:
        """Current season refreshes hourly; completed seasons are permanent."""
        return TTL_HOURLY if season_start == current_season_start() else TTL_PERMANENT

    @staticmethod
    def _position_codes(position: str) -> list[str]:
        p = position.strip().lower()
        if p not in _POSITION_CODES:
            raise ValueError(f"Unknown position {position!r}; use C/L/R/D, F, or 'skater'")
        return _POSITION_CODES[p]

    # -- normalization ---------------------------------------------------------

    @classmethod
    def _to_skater_stats(cls, r: dict[str, str], season_start: int) -> MoneyPuckSkaterStats:
        won, lost = _i(r.get("faceoffsWon")), _i(r.get("faceoffsLost"))
        total = won + lost
        assists = _i(r.get("I_F_primaryAssists")) + _i(r.get("I_F_secondaryAssists"))
        return MoneyPuckSkaterStats(
            player_id=_i(r.get("playerId")),
            season=season_start,
            name=r.get("name", ""),
            team=r.get("team", ""),
            position=r.get("position", ""),
            situation=r.get("situation", ""),
            games_played=_i(r.get("games_played")),
            icetime=_f(r.get("icetime")),
            goals=_i(r.get("I_F_goals")),
            assists=assists,
            points=_i(r.get("I_F_points")),
            x_goals=_f(r.get("I_F_xGoals")),
            shots_on_goal=_i(r.get("I_F_shotsOnGoal")),
            high_danger_shots=_i(r.get("I_F_highDangerShots")),
            high_danger_x_goals=_f(r.get("I_F_highDangerxGoals")),
            high_danger_goals=_i(r.get("I_F_highDangerGoals")),
            corsi_pct=_f(r.get("onIce_corsiPercentage")),
            fenwick_pct=_f(r.get("onIce_fenwickPercentage")),
            xgoals_pct=_f(r.get("onIce_xGoalsPercentage")),
            hits=_i(r.get("I_F_hits")),
            takeaways=_i(r.get("I_F_takeaways")),
            giveaways=_i(r.get("I_F_giveaways")),
            faceoffs_won=won,
            faceoffs_lost=lost,
            faceoff_win_pct=(won / total) if total else None,
            raw=dict(r),
        )

    @classmethod
    def _to_goalie_stats(cls, r: dict[str, str], season_start: int) -> MoneyPuckGoalieStats:
        shots_against = _i(r.get("ongoal"))
        goals_against = _i(r.get("goals"))
        return MoneyPuckGoalieStats(
            player_id=_i(r.get("playerId")),
            season=season_start,
            name=r.get("name", ""),
            team=r.get("team", ""),
            position=r.get("position", ""),
            situation=r.get("situation", ""),
            games_played=_i(r.get("games_played")),
            icetime=_f(r.get("icetime")),
            x_goals=_f(r.get("xGoals")),
            goals_against=goals_against,
            shots_against=shots_against,
            save_pct=(1 - goals_against / shots_against) if shots_against else None,
            unblocked_shot_attempts=_i(r.get("unblocked_shot_attempts")),
            rebounds=_i(r.get("rebounds")),
            x_rebounds=_f(r.get("xRebounds")),
            x_on_goal=_f(r.get("xOnGoal")),
            x_play_stopped=_f(r.get("xPlayStopped")),
            play_stopped=_i(r.get("playStopped")),
            low_danger_shots=_i(r.get("lowDangerShots")),
            medium_danger_shots=_i(r.get("mediumDangerShots")),
            high_danger_shots=_i(r.get("highDangerShots")),
            low_danger_x_goals=_f(r.get("lowDangerxGoals")),
            medium_danger_x_goals=_f(r.get("mediumDangerxGoals")),
            high_danger_x_goals=_f(r.get("highDangerxGoals")),
            low_danger_goals=_i(r.get("lowDangerGoals")),
            medium_danger_goals=_i(r.get("mediumDangerGoals")),
            high_danger_goals=_i(r.get("highDangerGoals")),
            blocked_shot_attempts=_i(r.get("blocked_shot_attempts")),
            penalty_minutes=_i(r.get("penalityMinutes")),
            penalties=_i(r.get("penalties")),
            raw=dict(r),
        )
