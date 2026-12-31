"""puckdata: multi-league hockey data with local caching."""

from pathlib import Path

from puckdata import config
from puckdata.config import Settings
from puckdata.moneypuck import MoneyPuckClient
from puckdata.nhl import NHLClient

__version__ = "0.1.0"

_nhl: NHLClient | None = None
_moneypuck: MoneyPuckClient | None = None


def _client() -> NHLClient:
    global _nhl
    if _nhl is None:
        _nhl = NHLClient()
    return _nhl


def _mp_client() -> MoneyPuckClient:
    global _moneypuck
    if _moneypuck is None:
        _moneypuck = MoneyPuckClient()
    return _moneypuck


def configure(**kwargs: object) -> Settings:
    """Update global settings (cache_dir, min_request_interval, offline, ...)."""
    return config.update(**kwargs)  # type: ignore[arg-type]


def cache_dir() -> Path:
    """Return the directory where puckdata stores its local cache."""
    return config.settings().cache_dir


def teams(league: str = "NHL", season: int | None = None, include_defunct: bool = False):
    """Teams for a league/season.

    By default only teams active in that season are returned; pass
    ``include_defunct=True`` for every franchise the source knows about.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().teams(season=season, include_defunct=include_defunct)


def standings(league: str = "NHL", season: int | None = None):
    """League standings for a season (defaults to the current season).

    ``season`` is the season's start year (e.g. ``2025`` for 2025-26).
    Returns a ``ModelList`` of ``Standing``.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().standings(season=season)


def schedule(league: str = "NHL", season: int | None = None, team: str | None = None):
    """Season schedule for the whole league or a single team (triCode)."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().schedule(season=season, team=team)


def games(
    league: str = "NHL",
    date: str | None = None,
    start: str | None = None,
    end: str | None = None,
):
    """Games on a date or date range (start/end YYYY-MM-DD, inclusive)."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().games(date=date, start=start, end=end)


def roster(league: str = "NHL", team: str | None = None, season: int | None = None):
    """Rosters for a team (triCode) or all active teams."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().roster(team=team, season=season)


def skater_stats(
    league: str = "NHL",
    season: int | None = None,
    team: str | None = None,
    position: str | None = None,
    playoffs: bool = False,
):
    """Skater season stats. position: C/L/R/D, F/forward, or 'skater'.

    ``playoffs=True`` returns playoff stat lines instead of regular season.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().skater_stats(season=season, team=team, position=position, playoffs=playoffs)


def goalie_stats(
    league: str = "NHL", season: int | None = None, team: str | None = None, playoffs: bool = False
):
    """Goalie season stats. ``playoffs=True`` returns playoff stat lines."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().goalie_stats(season=season, team=team, playoffs=playoffs)


def player_game_log(
    league: str = "NHL", player_id: int = 0, season: int | None = None, playoffs: bool = False
):
    """A player's game-by-game log for a season. ``playoffs=True`` for playoffs."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().player_game_log(player_id=player_id, season=season, playoffs=playoffs)


def box_score(league: str = "NHL", game_id: int = 0):
    """Box score for a game id (from games()/schedule())."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().box_score(game_id=game_id)


def play_by_play(league: str = "NHL", game_id: int = 0):
    """Play-by-play for a game id."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().play_by_play(game_id=game_id)


def realtime_skater_stats(
    league: str = "NHL",
    season: int | None = None,
    team: str | None = None,
    position: str | None = None,
    playoffs: bool = False,
):
    """Skater realtime stats: hits, giveaways, takeaways, blocked/missed shots.

    ``playoffs=True`` returns playoff stat lines (empty until a postseason
    has games). There is no goalie realtime report upstream.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().realtime_skater_stats(
        season=season, team=team, position=position, playoffs=playoffs
    )


def playoff_series(league: str = "NHL", season: int | None = None):
    """Playoff series for a season, flattened across rounds.

    ``season`` is the start year (e.g. 2025 for the 2025-26 postseason).
    Returns ``PlayoffSeries`` records sorted by round then series letter.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().playoff_series(season=season)


def playoff_bracket(league: str = "NHL", season: int | None = None):
    """Playoff bracket for a season with full seed/team detail.

    Same model as ``playoff_series`` but includes team names and seed ranks.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().playoff_bracket(season=season)


def series_schedule(league: str = "NHL", season: int | None = None, series: str = "A"):
    """Games in one playoff series (``series`` is the letter, e.g. "A")."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().series_schedule(season=season, series=series)


def find_player(
    query: str | None = None,
    *,
    league: str = "NHL",
    first: str | None = None,
    last: str | None = None,
    team: str | None = None,
    season: int | None = None,
    position: str | None = None,
):
    """Search players by name. Returns ``Player`` records (deduped by id).

    ``query`` is free text matched token-wise ("mcdavid", "connor mcdavid");
    ``first``/``last`` filter name parts; ``team`` (triCode), ``position``
    (C/L/R/D/G), and ``season`` (start year) narrow results. Names are
    matched accent/punctuation-insensitively, so last names that collide
    (e.g. the Tkachuks) are disambiguated by the filters. With
    ``season=None`` all indexed seasons plus the current one are searched.
    """
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().find_player(
        query=query, first=first, last=last, team=team, season=season, position=position
    )


def sync(league: str = "NHL", season: int | None = None, team: str | None = None) -> int:
    """Bulk-download a season's schedule into the local cache. Returns count."""
    if league.upper() != "NHL":
        raise NotImplementedError(f"league {league!r} is not implemented yet")
    return _client().sync_schedule(season=season, team=team)


def moneypuck_skater_stats(
    season: int | None = None,
    team: str | None = None,
    position: str | None = None,
    playoffs: bool = False,
    situation: str = "all",
):
    """MoneyPuck advanced skater stats (xG, Corsi, Fenwick, high-danger).

    NHL-only provider; ``player_id`` joins to NHL player ids. MoneyPuck data
    is free for non-commercial use with attribution — see
    https://moneypuck.com/about. ``season`` is the start year (e.g. 2025 for
    2025-26); ``situation`` is "all" (default), "5on5", "4on5", "5on4", or
    "other"; ``playoffs=True`` selects playoff stats.
    """
    return _mp_client().skater_stats(
        season=season, team=team, position=position, playoffs=playoffs, situation=situation
    )


def moneypuck_goalie_stats(
    season: int | None = None,
    team: str | None = None,
    playoffs: bool = False,
    situation: str = "all",
):
    """MoneyPuck advanced goalie stats (xG against, danger splits, save pct).

    Same parameters as ``moneypuck_skater_stats`` (minus ``position``).
    """
    return _mp_client().goalie_stats(
        season=season, team=team, playoffs=playoffs, situation=situation
    )
