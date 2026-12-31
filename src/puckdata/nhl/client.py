"""NHL data provider.

Sources:
- api-web.nhle.com/v1  — schedules, scores, standings (unofficial, no key)
- api.nhle.com/stats/rest/en — team/standing tables (unofficial, no key)

All responses are cached locally; raw upstream JSON is stored so normalization
can evolve without refetching.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, ClassVar

from puckdata.config import Settings
from puckdata.core.cache import TTL_DAILY, TTL_HOURLY, TTL_LIVE, TTL_PERMANENT, Cache
from puckdata.core.errors import FetchError
from puckdata.core.http import HttpClient
from puckdata.core.models import (
    BoxScore,
    BoxScorePlayer,
    Game,
    GameLogEntry,
    GameTeam,
    GoalieStats,
    ModelList,
    Play,
    Player,
    PlayoffSeries,
    RealtimeSkaterStats,
    SeriesTeam,
    SkaterStats,
    Standing,
    Team,
)
from puckdata.core.player_index import PlayerIndex, normalize_name
from puckdata.core.provider import Provider
from puckdata.core.seasons import season_id

WEB_BASE = "https://api-web.nhle.com/v1"
STATS_BASE = "https://api.nhle.com/stats/rest/en"
LEAGUE = "NHL"

# Built-in minimum seconds between requests, per resource. Live-ish endpoints
# get a more conservative default; override via
# ``puckdata.configure(rate_limits={"score": 60})``.
DEFAULT_MIN_INTERVAL = {
    "score": 15.0,
}


class NHLClient(Provider):
    LEAGUE = "NHL"

    def __init__(
        self,
        settings: Settings | None = None,
        cache: Cache | None = None,
        web: HttpClient | None = None,
        stats: HttpClient | None = None,
    ) -> None:
        super().__init__(settings, cache, default_min_interval=DEFAULT_MIN_INTERVAL)
        self.web = web or HttpClient(WEB_BASE, self.settings)
        self.stats = stats or HttpClient(STATS_BASE, self.settings)
        # In-memory memoization: derived lookups (team lists, active abbrevs)
        # are computed once per client and reused for the process lifetime.
        # The module-level client is a singleton, so this is effectively global.
        self._all_teams_memo: list[Team] | None = None
        self._teams_memo: dict[tuple[int, bool], ModelList[Team]] = {}
        self._player_index = PlayerIndex(self.settings)

    @staticmethod
    def _rows(payload: Any) -> list[dict[str, Any]]:
        """Stats REST wraps lists in {"data": [...], "total": N}."""
        if isinstance(payload, dict):
            return payload.get("data", [])
        return payload or []

    _WEB_RESOURCES: ClassVar[set[str]] = {
        "score",
        "club-schedule-season",
        "standings",
        "roster",
        "game-log",
        "boxscore",
        "play-by-play",
        "playoff-series",
        "playoff-bracket",
        "playoff-series-schedule",
    }

    @classmethod
    def _source(cls, resource: str) -> str:
        return "api-web.nhle.com" if resource in cls._WEB_RESOURCES else "api.nhle.com"

    # -- public API ----------------------------------------------------------

    def teams(self, season: int | None = None, include_defunct: bool = False) -> ModelList[Team]:
        """Teams in a season.

        By default returns only teams that played in that season (defunct
        franchises like the Nordiques or Arizona Coyotes are excluded for
        seasons they didn't play). Pass ``include_defunct=True`` for every
        franchise/name record the stats API knows about.
        """
        sid = season_id(season)
        start_year = int(sid[:4])
        key = (start_year, include_defunct)
        if key in self._teams_memo:
            return self._teams_memo[key]

        all_teams = self._all_teams()
        if include_defunct:
            result = ModelList(all_teams)
        elif start_year > int(season_id()[:4]):
            result = ModelList()
        else:
            if start_year == int(season_id()[:4]):
                active = {s.team_abbrev for s in self.standings(season=season)}
            else:
                active = self._active_abbrevs(season, all_teams, sid)
            result = ModelList(t for t in all_teams if t.abbrev in active)

        self._teams_memo[key] = result
        return result

    def _active_abbrevs(self, season: int | None, teams_list: list[Team], sid: str) -> set[str]:
        """Abbrevs with at least one scheduled game in a past season."""
        active: set[str] = set()
        for t in teams_list:
            try:
                data = self._cached(
                    "club-schedule-season",
                    {"season": sid, "team": t.abbrev},
                    self._season_ttl(season),
                    lambda iv, t=t: self.web.get_json(
                        f"/club-schedule-season/{t.abbrev}/{sid}", min_interval=iv
                    ),
                )
            except FetchError:
                continue
            if data.get("games"):
                active.add(t.abbrev)
        return active

    def _all_teams(self) -> list[Team]:
        """Every franchise the stats API knows about, unfiltered.

        The API lists name-era variants as separate rows sharing a triCode
        (e.g. "Utah Hockey Club" and "Utah Mammoth"); keep the newest record
        per abbrev. Memoized — the franchise list rarely changes.
        """
        if self._all_teams_memo is not None:
            return self._all_teams_memo
        rows = self._rows(
            self._cached(
                "teams",
                {},
                TTL_DAILY,
                lambda iv: self.stats.get_json("/team", {"limit": -1}, min_interval=iv),
            )
        )
        by_abbrev: dict[str, Team] = {}
        for r in rows:
            t = self._to_team(r)
            current = by_abbrev.get(t.abbrev)
            if current is None or t.id > current.id:
                by_abbrev[t.abbrev] = t
        self._all_teams_memo = list(by_abbrev.values())
        return self._all_teams_memo

    def standings(self, season: int | None = None, date: str | None = None) -> ModelList[Standing]:
        """Standings as of ``date`` (YYYY-MM-DD); defaults to now for the
        current season, or the end of the regular season for past seasons."""
        sid = season_id(season)
        day = date or self._standings_date(season)
        data = self._cached(
            "standings",
            {"season": sid, "date": day},
            TTL_HOURLY,
            lambda iv: self.web.get_json(f"/standings/{day}", min_interval=iv),
        )
        id_by_abbrev = {t.abbrev: t.id for t in self._all_teams()}
        return ModelList(self._to_standing(r, id_by_abbrev) for r in data.get("standings", []))

    @staticmethod
    def _standings_date(season: int | None) -> str:
        if season is None:
            season = int(season_id()[:4])
        current_start = int(season_id()[:4])
        if season >= current_start:
            return "now"
        # Past season: standings are final shortly after the regular season.
        return f"{season + 1}-04-18"

    def schedule(self, season: int | None = None, team: str | None = None) -> ModelList[Game]:
        """Full season schedule. ``team`` is a triCode like 'TOR'; omit for league-wide."""
        sid = season_id(season)
        if team:
            params = {"season": sid, "team": team.upper()}
            data = self._cached(
                "club-schedule-season",
                params,
                self._season_ttl(season),
                lambda iv: self.web.get_json(
                    f"/club-schedule-season/{team.upper()}/{sid}", min_interval=iv
                ),
            )
            return ModelList(self._to_game(g) for g in data.get("games", []))

        # League-wide: merge every team's schedule.
        games: dict[int, Game] = {}
        for t in self.teams(season=season):
            for g in self.schedule(season=season, team=t.abbrev):
                games[g.id] = g
        return ModelList(sorted(games.values(), key=lambda g: g.game_date))

    def games(
        self,
        date: str | None = None,
        start: str | None = None,
        end: str | None = None,
    ) -> ModelList[Game]:
        """Games on a date or date range.

        ``date`` is a single day (YYYY-MM-DD, defaults to today UTC).
        ``start``/``end`` (YYYY-MM-DD, inclusive) fetch every day in the range —
        each day is a separate cached request, so large ranges take a while on
        first fetch but are instant afterwards.
        """
        if start is None and end is None:
            return self._games_on(date or dt.datetime.now(dt.UTC).date().isoformat())

        first = dt.date.fromisoformat(start or end or "")
        last = dt.date.fromisoformat(end or start or "")
        if first > last:
            first, last = last, first
        out: dict[int, Game] = {}
        day = first
        while day <= last:
            for g in self._games_on(day.isoformat()):
                out[g.id] = g
            day += dt.timedelta(days=1)
        return ModelList(sorted(out.values(), key=lambda g: g.game_date))

    def _games_on(self, day: str) -> ModelList[Game]:
        data = self._cached(
            "score",
            {"date": day},
            TTL_LIVE if day >= dt.date.today().isoformat() else TTL_PERMANENT,
            lambda iv: self.web.get_json(f"/score/{day}", min_interval=iv),
        )
        return ModelList(self._to_game(g) for g in data.get("games", []))

    def roster(self, team: str | None = None, season: int | None = None) -> ModelList[Player]:
        """Team roster(s). ``team`` is a triCode; omit for all active teams."""
        sid = season_id(season)
        abbrevs = [team.upper()] if team else [t.abbrev for t in self.teams(season=season)]
        players: list[Player] = []
        for abbr in abbrevs:
            data = self._cached(
                "roster",
                {"season": sid, "team": abbr},
                self._season_ttl(season),
                lambda iv, a=abbr: self.web.get_json(f"/roster/{a}/{sid}", min_interval=iv),
            )
            for group in ("forwards", "defensemen", "goalies"):
                for r in data.get(group, []):
                    players.append(self._to_roster_player(r, abbr))
        return ModelList(players)

    def skater_stats(
        self,
        season: int | None = None,
        team: str | None = None,
        position: str | None = None,
        playoffs: bool = False,
    ) -> ModelList[SkaterStats]:
        """Skater season stats. ``position`` accepts C/L/R/D (or F/forward for all).

        ``playoffs=True`` returns playoff stat lines instead of regular season.
        """
        codes = self._position_codes(position) if position else [None]
        out: dict[int, SkaterStats] = {}
        for code in codes:
            for s in self._skater_report(season, team, code, playoffs):
                out[s.player_id] = s
        return ModelList(sorted(out.values(), key=lambda s: (-s.points, s.player_id)))

    def goalie_stats(
        self, season: int | None = None, team: str | None = None, playoffs: bool = False
    ) -> ModelList[GoalieStats]:
        """Goalie season stats. ``playoffs=True`` returns playoff stat lines."""
        return self._goalie_report(season, team, playoffs)

    def realtime_skater_stats(
        self,
        season: int | None = None,
        team: str | None = None,
        position: str | None = None,
        playoffs: bool = False,
    ) -> ModelList[RealtimeSkaterStats]:
        """Skater realtime stats (hits, giveaways, takeaways, blocked/missed shots).

        ``position`` accepts the same values as ``skater_stats()``.
        ``playoffs=True`` returns playoff stat lines.
        """
        codes = self._position_codes(position) if position else [None]
        out: dict[int, RealtimeSkaterStats] = {}
        for code in codes:
            for s in self._realtime_skater_report(season, team, code, playoffs):
                out[s.player_id] = s
        return ModelList(sorted(out.values(), key=lambda s: (-s.hits, s.player_id)))

    def player_game_log(
        self, player_id: int, season: int | None = None, playoffs: bool = False
    ) -> ModelList[GameLogEntry]:
        """A player's game-by-game log for a season (skater-oriented fields).

        ``playoffs=True`` returns the playoff game log.
        """
        sid = season_id(season)
        game_type = 3 if playoffs else 2
        data = self._cached(
            "game-log",
            {"player": player_id, "season": sid, "gameType": game_type},
            self._season_ttl(season),
            lambda iv: self.web.get_json(
                f"/player/{player_id}/game-log/{sid}/{game_type}", min_interval=iv
            ),
        )
        return ModelList(self._to_game_log_entry(g) for g in data.get("gameLog", []))

    def box_score(self, game_id: int) -> BoxScore:
        """Box score for a game (see ``games()`` for ids)."""
        data = self._cached(
            "boxscore",
            {"game": game_id},
            TTL_PERMANENT,
            lambda iv: self.web.get_json(f"/gamecenter/{game_id}/boxscore", min_interval=iv),
        )
        pbg = data.get("playerByGameStats", {})
        return BoxScore(
            game_id=game_id,
            home=self._box_score_team(pbg.get("homeTeam", {})),
            away=self._box_score_team(pbg.get("awayTeam", {})),
        )

    def play_by_play(self, game_id: int) -> ModelList[Play]:
        """Play-by-play for a game."""
        data = self._cached(
            "play-by-play",
            {"game": game_id},
            TTL_PERMANENT,
            lambda iv: self.web.get_json(f"/gamecenter/{game_id}/play-by-play", min_interval=iv),
        )
        return ModelList(self._to_play(p) for p in data.get("plays", []))

    def playoff_series(self, season: int | None = None) -> ModelList[PlayoffSeries]:
        """Playoff series for a season, flattened across rounds.

        Uses the series carousel endpoint; ``series_letter`` runs "A"-"E"
        roughly in order of play. ``season`` is the start year (e.g. 2025 for
        the 2025-26 postseason).
        """
        sid = season_id(season)
        data = self._cached(
            "playoff-series",
            {"season": sid},
            self._season_ttl(season),
            lambda iv: self.web.get_json(f"/playoff-series/carousel/{sid}", min_interval=iv),
        )
        out = [
            self._to_carousel_series(s)
            for rnd in data.get("rounds", [])
            for s in rnd.get("series", [])
        ]
        return ModelList(sorted(out, key=lambda s: (s.round_number, s.series_letter)))

    def playoff_bracket(self, season: int | None = None) -> ModelList[PlayoffSeries]:
        """Playoff bracket for a season with full seed/team detail.

        Same ``PlayoffSeries`` model as ``playoff_series`` but sourced from the
        bracket endpoint, which includes team names and seed ranks. ``season``
        is the start year; the upstream ``year`` param is the playoff-ending
        year and is mapped internally.
        """
        sid = season_id(season)
        bracket_year = int(sid[:4]) + 1
        data = self._cached(
            "playoff-bracket",
            {"season": sid},
            self._season_ttl(season),
            lambda iv: self.web.get_json(f"/playoff-bracket/{bracket_year}", min_interval=iv),
        )
        return ModelList(self._to_bracket_series(s) for s in data.get("series", []))

    def series_schedule(self, season: int | None = None, series: str = "A") -> ModelList[Game]:
        """Games in one playoff series.

        ``series`` is the series letter ("A", "B", ... — see
        ``playoff_series()`` for the mapping). Returns ``Game`` objects;
        team scores populate once games are final.
        """
        sid = season_id(season)
        letter = series.strip().upper()
        data = self._cached(
            "playoff-series-schedule",
            {"season": sid, "series": letter},
            self._season_ttl(season),
            lambda iv: self.web.get_json(
                f"/schedule/playoff-series/{sid}/{letter}", min_interval=iv
            ),
        )
        return ModelList(self._to_playoff_game(g) for g in data.get("games", []))

    def find_player(
        self,
        query: str | None = None,
        first: str | None = None,
        last: str | None = None,
        team: str | None = None,
        season: int | None = None,
        position: str | None = None,
    ) -> ModelList[Player]:
        """Search players by name, returning matching ``Player`` records.

        ``query`` is free text matched token-wise against the full name, so
        "mcdavid", "connor mcdavid", and "mcdavid connor" all work.
        ``first``/``last`` filter the respective name parts (substring,
        accent/punctuation-insensitive). ``team`` filters by triCode,
        ``position`` by position code (C/L/R/D/G), and ``season`` by season
        start year.

        With ``season=None`` the search covers every indexed season plus the
        current one; pass a year to restrict to that season. Results are
        deduplicated by player id — one ``Player`` per id, preferring the most
        recent matching season — sorted by name. The index persists in the
        local cache, so repeat searches are instant.
        """
        if not any([query, first, last]):
            raise ValueError("find_player requires a name: query, first, or last")

        self._seasons_to_index(season)
        rows = self._player_index.rows(LEAGUE, season)
        tokens = normalize_name(query or "")[0].split()
        first_q = normalize_name(first)[0] if first else ""
        last_q = normalize_name(last)[0] if last else ""
        team_u = team.upper() if team else None
        pos_u = position.strip().upper() if position else None

        matches: dict[int, dict[str, Any]] = {}
        for r in rows:
            if tokens and not all(t in r["norm_name"] for t in tokens):
                continue
            if first_q and first_q not in r["norm_first"]:
                continue
            if last_q and last_q not in r["norm_last"]:
                continue
            if team_u and team_u not in {a.strip() for a in r["team"].split(",")}:
                continue
            if pos_u and r["position"].upper() != pos_u:
                continue
            # Dedupe by player id, preferring the most recent season.
            cur = matches.get(r["player_id"])
            if cur is None or r["season"] > cur["season"]:
                matches[r["player_id"]] = r

        players = [
            Player(
                id=r["player_id"],
                name=r["name"],
                position=r["position"],
                team_abbrev=r["team"].split(",")[0].strip(),
                season=r["season"],
                raw=r,
            )
            for r in matches.values()
        ]
        players.sort(key=lambda p: p.name.lower())
        return ModelList(players)

    def _seasons_to_index(self, season: int | None) -> list[int]:
        """Seasons to ensure are indexed: the requested one, or current + all
        previously indexed seasons when no season is given."""
        if season is not None:
            seasons = [season]
        else:
            seasons = sorted(self._player_index.seasons(LEAGUE) | {int(season_id()[:4])})
        for s in seasons:
            self._ensure_players_indexed(s)
        return seasons

    def _ensure_players_indexed(self, season: int) -> None:
        """Populate the player index for a season from stats summaries.

        Skater and goalie season summaries already flow through the response
        cache, so this is cheap when stats were previously fetched.
        """
        if self._player_index.has_season(LEAGUE, season):
            return
        entries = [
            {
                "player_id": s.player_id,
                "name": s.name,
                "team": s.team_abbrev,
                "position": s.position,
            }
            for s in self.skater_stats(season=season)
        ]
        entries += [
            {
                "player_id": g.player_id,
                "name": g.name,
                "team": g.team_abbrev,
                "position": "G",
            }
            for g in self.goalie_stats(season=season)
        ]
        self._player_index.upsert(LEAGUE, season, entries)

    def sync_schedule(self, season: int | None = None, team: str | None = None) -> int:
        """Bulk-download schedule(s) into the cache. Returns games cached."""
        return len(self.schedule(season=season, team=team))

    # -- stats REST helpers ----------------------------------------------------

    _PAGE_SIZE = 100

    def _stats_report(
        self,
        resource: str,
        report: str,
        cayenne_exp: str,
        sort_prop: str,
        ttl: float | None,
    ) -> list[dict[str, Any]]:
        """Fetch all pages of a stats REST report.

        The API requires the full nhl.com request shape: season as a
        ``seasonId<=X and seasonId>=X`` range, ``gameTypeId`` exact match,
        canonical condition order, all of sort/isAggregate/isGame/start/limit,
        and pagination (max 100 rows per page).
        """
        sort = (
            f'[{{"property":"{sort_prop}","direction":"DESC"}},'
            '{"property":"playerId","direction":"ASC"}]'
        )
        rows: list[dict[str, Any]] = []
        total: int | None = None
        start = 0
        while total is None or start < total:
            payload = self._cached(
                resource,
                {
                    "report": report,
                    "exp": cayenne_exp,
                    "sort": sort,
                    "start": start,
                },
                ttl,
                lambda iv, s=start: self.stats.get_json(
                    f"/{report}",
                    {
                        "cayenneExp": cayenne_exp,
                        "sort": sort,
                        "isAggregate": "false",
                        "isGame": "false",
                        "start": s,
                        "limit": self._PAGE_SIZE,
                    },
                    min_interval=iv,
                ),
            )
            page = self._rows(payload)
            rows.extend(page)
            total = payload.get("total", len(rows)) if isinstance(payload, dict) else len(rows)
            if len(page) < self._PAGE_SIZE:
                break
            start += self._PAGE_SIZE
        return rows

    def _season_exp(
        self, season: int | None, extra: list[str] | None = None, game_type: int = 2
    ) -> str:
        """Build a canonical-order cayenneExp for a season.

        Field order is alphabetical with ``<=`` before ``>=`` on seasonId.
        """
        sid = season_id(season)
        # Canonical order: conditions sorted by field name; seasonId bounds
        # (<= before >=) come last since "seasonId" sorts after the rest.
        conds = [f"gameTypeId={game_type}", *(extra or [])]
        conds.sort(key=lambda c: c.split("=")[0])
        return " and ".join(conds + [f"seasonId<={sid}", f"seasonId>={sid}"])

    def _franchise_id(self, team: str) -> int:
        abbr = team.upper()
        for t in self._all_teams():
            if t.abbrev == abbr and t.franchise_id is not None:
                return t.franchise_id
        raise FetchError(f"Unknown NHL team abbrev: {team!r}")

    @staticmethod
    def _position_codes(position: str) -> list[str]:
        p = position.strip().lower()
        mapping = {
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
        if p not in mapping:
            raise FetchError(f"Unknown position {position!r}; use C/L/R/D, F, or 'skater'")
        return mapping[p]

    def _skater_report(
        self,
        season: int | None,
        team: str | None,
        position_code: str | None,
        playoffs: bool = False,
    ) -> list[SkaterStats]:
        extra: list[str] = []
        if team:
            extra.append(f"franchiseId={self._franchise_id(team)}")
        if position_code:
            extra.append(f'positionCode="{position_code}"')
        exp = self._season_exp(season, extra or None, game_type=3 if playoffs else 2)
        rows = self._stats_report(
            "skater-summary", "skater/summary", exp, "points", self._season_ttl(season)
        )
        return [self._to_skater_stats(r) for r in rows]

    def _realtime_skater_report(
        self,
        season: int | None,
        team: str | None,
        position_code: str | None,
        playoffs: bool = False,
    ) -> list[RealtimeSkaterStats]:
        extra: list[str] = []
        if team:
            extra.append(f"franchiseId={self._franchise_id(team)}")
        if position_code:
            extra.append(f'positionCode="{position_code}"')
        exp = self._season_exp(season, extra or None, game_type=3 if playoffs else 2)
        rows = self._stats_report(
            "skater-realtime", "skater/realtime", exp, "hits", self._season_ttl(season)
        )
        return [self._to_realtime_skater_stats(r) for r in rows]

    def _goalie_report(
        self, season: int | None, team: str | None, playoffs: bool = False
    ) -> ModelList[GoalieStats]:
        extra = [f"franchiseId={self._franchise_id(team)}"] if team else []
        exp = self._season_exp(season, extra or None, game_type=3 if playoffs else 2)
        rows = self._stats_report(
            "goalie-summary", "goalie/summary", exp, "wins", self._season_ttl(season)
        )
        return ModelList(self._to_goalie_stats(r) for r in rows)

    # -- normalization ---------------------------------------------------------

    @staticmethod
    def _txt(v: Any) -> str:
        """api-web localizes strings as {"default": ..., "fr": ...}."""
        if isinstance(v, dict):
            return v.get("default", "")
        return v or ""

    @classmethod
    def _to_team(cls, r: dict[str, Any]) -> Team:
        return Team(
            id=int(r["id"]),
            name=cls._txt(r.get("fullName") or r.get("name")),
            abbrev=r.get("triCode") or r.get("abbrev") or "",
            franchise_id=r.get("franchiseId"),
            raw=r,
        )

    @classmethod
    def _to_standing(
        cls, r: dict[str, Any], id_by_abbrev: dict[str, int] | None = None
    ) -> Standing:
        abbrev = cls._txt(r.get("teamAbbrev"))
        return Standing(
            team_id=(id_by_abbrev or {}).get(abbrev, 0),
            team_name=cls._txt(r.get("teamName")),
            team_abbrev=abbrev,
            games_played=int(r.get("gamesPlayed", 0)),
            wins=int(r.get("wins", 0)),
            losses=int(r.get("losses", 0)),
            ot_losses=int(r.get("otLosses", 0)),
            points=int(r.get("points", 0)),
            division_rank=r.get("divisionSequence"),
            conference_rank=r.get("conferenceSequence"),
            raw=r,
        )

    @classmethod
    def _to_game_team(cls, t: dict[str, Any]) -> GameTeam:
        return GameTeam(
            id=int(t.get("id", 0)),
            name=cls._txt(t.get("name")),
            abbrev=cls._txt(t.get("abbrev")),
            score=t.get("score"),
            sog=t.get("sog"),
            logo=t.get("logo", ""),
        )

    @classmethod
    def _to_game(cls, g: dict[str, Any]) -> Game:
        home = cls._to_game_team(g["homeTeam"]) if g.get("homeTeam") else None
        away = cls._to_game_team(g["awayTeam"]) if g.get("awayTeam") else None
        if home is not None:
            home.score = g.get("homeScore", home.score)
        if away is not None:
            away.score = g.get("awayScore", away.score)
        venue = g.get("venue")
        return Game(
            id=int(g.get("id", g.get("gamePk", 0))),
            game_date=g.get("gameDate", ""),
            game_type=int(g.get("gameType", 0)),
            state=g.get("gameState", "OFF"),
            venue=venue.get("default", "") if isinstance(venue, dict) else "",
            home=home,
            away=away,
            raw=g,
        )

    def _season_ttl(self, season: int | None) -> float | None:
        sid = season_id(season)
        current = season_id()
        return TTL_HOURLY if sid == current else TTL_PERMANENT

    # -- player/stat normalization ---------------------------------------------

    @classmethod
    def _to_roster_player(cls, r: dict[str, Any], team_abbrev: str) -> Player:
        return Player(
            id=int(r["id"]),
            name=f"{cls._txt(r.get('firstName'))} {cls._txt(r.get('lastName'))}".strip(),
            position=r.get("positionCode", ""),
            team_abbrev=team_abbrev,
            shoots_catches=r.get("shootsCatches", ""),
            sweater_number=r.get("sweaterNumber"),
            headshot=r.get("headshot", ""),
            raw=r,
        )

    @staticmethod
    def _i(v: Any) -> int:
        return int(v) if v is not None else 0

    @staticmethod
    def _f(v: Any) -> float | None:
        return float(v) if v is not None else None

    @classmethod
    def _to_skater_stats(cls, r: dict[str, Any]) -> SkaterStats:
        return SkaterStats(
            player_id=int(r["playerId"]),
            name=r.get("skaterFullName", ""),
            team_abbrev=r.get("teamAbbrevs", ""),
            position=r.get("positionCode", ""),
            games_played=cls._i(r.get("gamesPlayed")),
            goals=cls._i(r.get("goals")),
            assists=cls._i(r.get("assists")),
            points=cls._i(r.get("points")),
            plus_minus=cls._i(r.get("plusMinus")),
            penalty_minutes=cls._i(r.get("penaltyMinutes")),
            shots=cls._i(r.get("shots")),
            shooting_pct=cls._f(r.get("shootingPct")),
            power_play_goals=cls._i(r.get("ppGoals")),
            power_play_points=cls._i(r.get("ppPoints")),
            short_handed_goals=cls._i(r.get("shGoals")),
            short_handed_points=cls._i(r.get("shPoints")),
            game_winning_goals=cls._i(r.get("gameWinningGoals")),
            ev_goals=cls._i(r.get("evGoals")),
            ev_points=cls._i(r.get("evPoints")),
            faceoff_win_pct=cls._f(r.get("faceoffWinPct")),
            time_on_ice_per_game=cls._f(r.get("timeOnIcePerGame")),
            raw=r,
        )

    @classmethod
    def _to_realtime_skater_stats(cls, r: dict[str, Any]) -> RealtimeSkaterStats:
        return RealtimeSkaterStats(
            player_id=int(r["playerId"]),
            name=r.get("skaterFullName", ""),
            team_abbrev=r.get("teamAbbrevs", ""),
            position=r.get("positionCode", ""),
            games_played=cls._i(r.get("gamesPlayed")),
            hits=cls._i(r.get("hits")),
            hits_per_60=cls._f(r.get("hitsPer60")),
            giveaways=cls._i(r.get("giveaways")),
            giveaways_per_60=cls._f(r.get("giveawaysPer60")),
            takeaways=cls._i(r.get("takeaways")),
            takeaways_per_60=cls._f(r.get("takeawaysPer60")),
            blocked_shots=cls._i(r.get("blockedShots")),
            blocked_shots_per_60=cls._f(r.get("blockedShotsPer60")),
            shot_attempts_blocked=cls._i(r.get("shotAttemptsBlocked")),
            total_shot_attempts=cls._i(r.get("totalShotAttempts")),
            missed_shots=cls._i(r.get("missedShots")),
            empty_net_goals=cls._i(r.get("emptyNetGoals")),
            empty_net_assists=cls._i(r.get("emptyNetAssists")),
            empty_net_points=cls._i(r.get("emptyNetPoints")),
            first_goals=cls._i(r.get("firstGoals")),
            ot_goals=cls._i(r.get("otGoals")),
            time_on_ice_per_game=cls._f(r.get("timeOnIcePerGame")),
            shoots_catches=r.get("shootsCatches", ""),
            raw=r,
        )

    @classmethod
    def _to_goalie_stats(cls, r: dict[str, Any]) -> GoalieStats:
        return GoalieStats(
            player_id=int(r["playerId"]),
            name=r.get("goalieFullName", ""),
            team_abbrev=r.get("teamAbbrevs", ""),
            games_played=cls._i(r.get("gamesPlayed")),
            games_started=cls._i(r.get("gamesStarted")),
            wins=cls._i(r.get("wins")),
            losses=cls._i(r.get("losses")),
            ot_losses=cls._i(r.get("otLosses")),
            ties=cls._i(r.get("ties")),
            goals_against=cls._i(r.get("goalsAgainst")),
            goals_against_average=cls._f(r.get("goalsAgainstAverage")),
            saves=cls._i(r.get("saves")),
            shots_against=cls._i(r.get("shotsAgainst")),
            save_pct=cls._f(r.get("savePct")),
            shutouts=cls._i(r.get("shutouts")),
            penalty_minutes=cls._i(r.get("penaltyMinutes")),
            time_on_ice=cls._f(r.get("timeOnIce")),
            raw=r,
        )

    @classmethod
    def _to_game_log_entry(cls, g: dict[str, Any]) -> GameLogEntry:
        return GameLogEntry(
            game_id=int(g.get("gameId", 0)),
            game_date=g.get("gameDate", ""),
            team_abbrev=g.get("teamAbbrev", ""),
            opponent_abbrev=g.get("opponentAbbrev", ""),
            home_road=g.get("homeRoadFlag", ""),
            goals=cls._i(g.get("goals")),
            assists=cls._i(g.get("assists")),
            points=cls._i(g.get("points")),
            plus_minus=cls._i(g.get("plusMinus")),
            shots=cls._i(g.get("shots")),
            toi=g.get("toi", ""),
            pim=cls._i(g.get("pim")),
            power_play_goals=cls._i(g.get("powerPlayGoals")),
            power_play_points=cls._i(g.get("powerPlayPoints")),
            game_winning_goals=cls._i(g.get("gameWinningGoals")),
            ot_goals=cls._i(g.get("otGoals")),
            short_handed_goals=cls._i(g.get("shorthandedGoals")),
            short_handed_points=cls._i(g.get("shorthandedPoints")),
            raw=g,
        )

    def _box_score_team(self, team_stats: dict[str, Any]) -> ModelList[BoxScorePlayer]:
        players: list[BoxScorePlayer] = []
        for group in ("forwards", "defense", "goalies"):
            for r in team_stats.get(group, []):
                players.append(self._to_box_score_player(r))
        return ModelList(players)

    @classmethod
    def _to_box_score_player(cls, r: dict[str, Any]) -> BoxScorePlayer:
        return BoxScorePlayer(
            player_id=int(r.get("playerId", 0)),
            name=cls._txt(r.get("name")),
            position=r.get("position", ""),
            sweater_number=r.get("sweaterNumber"),
            toi=r.get("toi", ""),
            sog=r.get("sog"),
            goals=cls._i(r.get("goals")),
            assists=cls._i(r.get("assists")),
            points=cls._i(r.get("points")),
            pim=cls._i(r.get("pim")),
            hits=cls._i(r.get("hits")),
            blocked_shots=cls._i(r.get("blockedShots")),
            giveaways=cls._i(r.get("giveaways")),
            takeaways=cls._i(r.get("takeaways")),
            plus_minus=cls._i(r.get("plusMinus")),
            power_play_goals=cls._i(r.get("powerPlayGoals")),
            shots_against=cls._i(r.get("shotsAgainst")),
            saves=cls._i(r.get("saves")),
            goals_against=cls._i(r.get("goalsAgainst")),
            starter=bool(r.get("starter", False)),
            raw=r,
        )

    @classmethod
    def _to_play(cls, p: dict[str, Any]) -> Play:
        pd_ = p.get("periodDescriptor", {})
        return Play(
            event_id=int(p.get("eventId", 0)),
            period=int(pd_.get("number", 0)),
            period_type=pd_.get("periodType", ""),
            time_in_period=p.get("timeInPeriod", ""),
            time_remaining=p.get("timeRemaining", ""),
            type_code=int(p.get("typeCode", 0)),
            type_desc_key=p.get("typeDescKey", ""),
            situation_code=p.get("situationCode", ""),
            sort_order=int(p.get("sortOrder", 0)),
            details=p.get("details", {}),
            raw=p,
        )

    # -- playoff normalization ---------------------------------------------------

    @classmethod
    def _to_series_team(
        cls, t: dict[str, Any] | None, wins: int | None = None
    ) -> SeriesTeam | None:
        if not t:
            return None
        return SeriesTeam(
            id=int(t.get("id", 0)),
            abbrev=t.get("abbrev", ""),
            name=cls._txt(t.get("name")),
            wins=t.get("wins", wins),
            logo=t.get("logo", ""),
            raw=t,
        )

    @classmethod
    def _to_carousel_series(cls, s: dict[str, Any]) -> PlayoffSeries:
        return PlayoffSeries(
            series_letter=s.get("seriesLetter", ""),
            round_number=int(s.get("roundNumber", 0)),
            round_label=s.get("seriesLabel", ""),
            top_seed=cls._to_series_team(s.get("topSeed")),
            bottom_seed=cls._to_series_team(s.get("bottomSeed")),
            needed_to_win=s.get("neededToWin"),
            winning_team_id=s.get("winningTeamId"),
            losing_team_id=s.get("losingTeamId"),
            series_url=s.get("seriesLink", ""),
            raw=s,
        )

    @classmethod
    def _to_bracket_series(cls, s: dict[str, Any]) -> PlayoffSeries:
        return PlayoffSeries(
            series_letter=s.get("seriesLetter", ""),
            round_number=int(s.get("playoffRound", 0)),
            round_label=s.get("seriesTitle", ""),
            top_seed=cls._to_series_team(s.get("topSeedTeam"), s.get("topSeedWins")),
            bottom_seed=cls._to_series_team(s.get("bottomSeedTeam"), s.get("bottomSeedWins")),
            top_seed_rank=s.get("topSeedRank"),
            bottom_seed_rank=s.get("bottomSeedRank"),
            winning_team_id=s.get("winningTeamId"),
            losing_team_id=s.get("losingTeamId"),
            series_url=s.get("seriesUrl", ""),
            raw=s,
        )

    @classmethod
    def _to_playoff_game(cls, g: dict[str, Any]) -> Game:
        def team(t: dict[str, Any] | None) -> GameTeam | None:
            if not t:
                return None
            name = cls._txt(t.get("name")) or " ".join(
                x for x in (cls._txt(t.get("placeName")), cls._txt(t.get("commonName"))) if x
            )
            return GameTeam(
                id=int(t.get("id", 0)),
                name=name,
                abbrev=t.get("abbrev", ""),
                score=t.get("score"),
                logo=t.get("logo", ""),
            )

        return Game(
            id=int(g.get("id", 0)),
            game_date=g.get("startTimeUTC", ""),
            game_type=int(g.get("gameType", 3)),
            state=g.get("gameState", "OFF"),
            venue=cls._txt(g.get("venue")),
            home=team(g.get("homeTeam")),
            away=team(g.get("awayTeam")),
            raw=g,
        )
