"""Canonical hockey models returned by puckdata.

All models are dataclasses. Use ``to_dataframe()`` (requires the ``dataframe``
extra: ``pip install puckdata[dataframe]``) to convert a list of models to a
pandas DataFrame.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


def to_dataframe(items: list[Any]) -> Any:
    """Convert a list of dataclass instances to a pandas DataFrame."""
    try:
        import pandas as pd
    except ImportError as exc:
        raise ImportError(
            "pandas is required for to_dataframe(); install with `pip install puckdata[dataframe]`"
        ) from exc
    if not items:
        return pd.DataFrame()
    return pd.DataFrame([asdict(i) for i in items])


class ModelList(list[Any]):
    """A list of puckdata models with a ``.to_dataframe()`` convenience method.

    All puckdata functions return this type, so ``pd.standings().to_dataframe()``
    works directly.
    """

    def to_dataframe(self) -> Any:
        return to_dataframe(list(self))


@dataclass
class Team:
    """A hockey team/franchise."""

    id: int
    name: str
    abbrev: str
    location: str = ""
    division: str = ""
    conference: str = ""
    logo: str = ""
    franchise_id: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class GameTeam:
    """A team as it appears in a game (with score/context)."""

    id: int
    name: str
    abbrev: str
    score: int | None = None
    sog: int | None = None  # shots on goal
    logo: str = ""


@dataclass
class Game:
    """A scheduled or completed game."""

    id: int
    game_date: str  # ISO 8601 UTC
    game_type: int  # 1=preseason, 2=regular, 3=playoffs (NHL convention)
    state: str  # OFF / LIVE / FINAL
    venue: str = ""
    home: GameTeam | None = None
    away: GameTeam | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class Standing:
    """A team's standing row for a season."""

    team_id: int
    team_name: str
    team_abbrev: str
    games_played: int
    wins: int
    losses: int
    ot_losses: int
    points: int
    division_rank: int | None = None
    conference_rank: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class Player:
    """A player (roster entry or profile)."""

    id: int
    name: str
    position: str = ""
    team_id: int | None = None
    team_abbrev: str = ""
    season: int | None = None  # season start year, when known (e.g. from find_player)
    shoots_catches: str = ""
    sweater_number: int | None = None
    headshot: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class SkaterStats:
    """Season stat line for a skater."""

    player_id: int
    name: str
    team_abbrev: str
    position: str
    games_played: int
    goals: int
    assists: int
    points: int
    plus_minus: int
    penalty_minutes: int
    shots: int
    shooting_pct: float | None
    power_play_goals: int
    power_play_points: int
    short_handed_goals: int
    short_handed_points: int
    game_winning_goals: int
    ev_goals: int
    ev_points: int
    faceoff_win_pct: float | None
    time_on_ice_per_game: float | None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class RealtimeSkaterStats:
    """Realtime/advanced counting stats for a skater (NHL "realtime" report).

    Covers effort and chance-creation stats not in ``SkaterStats``: hits,
    giveaways, takeaways, blocked shots, missed shots, and empty-net
    production. Regular season only — the upstream report has no playoff
    variant. Rate fields are per-60-minutes unless noted.
    """

    player_id: int
    name: str
    team_abbrev: str
    position: str
    games_played: int
    hits: int
    hits_per_60: float | None
    giveaways: int
    giveaways_per_60: float | None
    takeaways: int
    takeaways_per_60: float | None
    blocked_shots: int
    blocked_shots_per_60: float | None
    shot_attempts_blocked: int
    total_shot_attempts: int
    missed_shots: int
    empty_net_goals: int
    empty_net_assists: int
    empty_net_points: int
    first_goals: int
    ot_goals: int
    time_on_ice_per_game: float | None
    shoots_catches: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class GoalieStats:
    """Season stat line for a goalie."""

    player_id: int
    name: str
    team_abbrev: str
    games_played: int
    games_started: int
    wins: int
    losses: int
    ot_losses: int
    ties: int
    goals_against: int
    goals_against_average: float | None
    saves: int
    shots_against: int
    save_pct: float | None
    shutouts: int
    penalty_minutes: int
    time_on_ice: float | None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class GameLogEntry:
    """A player's stat line for a single game."""

    game_id: int
    game_date: str
    team_abbrev: str
    opponent_abbrev: str
    home_road: str
    goals: int
    assists: int
    points: int
    plus_minus: int
    shots: int
    toi: str
    pim: int
    power_play_goals: int
    power_play_points: int
    game_winning_goals: int
    ot_goals: int
    short_handed_goals: int
    short_handed_points: int
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class BoxScorePlayer:
    """A player's box-score line for one game."""

    player_id: int
    name: str
    position: str
    sweater_number: int | None
    toi: str
    sog: int | None
    goals: int
    assists: int
    points: int
    pim: int
    hits: int
    blocked_shots: int
    giveaways: int
    takeaways: int
    plus_minus: int
    power_play_goals: int
    shots_against: int
    saves: int
    goals_against: int
    starter: bool
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class BoxScore:
    """Box score for a game: home and away player lines."""

    game_id: int
    home: ModelList[BoxScorePlayer]
    away: ModelList[BoxScorePlayer]


@dataclass
class MoneyPuckSkaterStats:
    """Advanced skater stats for a season (MoneyPuck provider, NHL only).

    Percentages (``corsi_pct``, ``fenwick_pct``, ``xgoals_pct``) are 0-1
    fractions measuring the player's on-ice team rates. ``player_id`` matches
    the NHL player id.
    """

    player_id: int
    season: int
    name: str
    team: str
    position: str
    situation: str  # "all", "5on5", "4on5", "5on4", "other"
    games_played: int
    icetime: float | None  # seconds
    goals: int
    assists: int
    points: int
    x_goals: float | None  # individual expected goals (I_F_xGoals)
    shots_on_goal: int
    high_danger_shots: int
    high_danger_x_goals: float | None
    high_danger_goals: int
    corsi_pct: float | None
    fenwick_pct: float | None
    xgoals_pct: float | None
    hits: int
    takeaways: int
    giveaways: int
    faceoffs_won: int
    faceoffs_lost: int
    faceoff_win_pct: float | None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class MoneyPuckGoalieStats:
    """Advanced goalie stats for a season (MoneyPuck provider, NHL only).

    ``shots_against`` is shots on goal faced (upstream ``ongoal``);
    ``save_pct`` is derived as ``(shots_against - goals_against) /
    shots_against`` and does not account for empty-net situations.
    ``player_id`` matches the NHL player id.
    """

    player_id: int
    season: int
    name: str
    team: str
    position: str
    situation: str
    games_played: int
    icetime: float | None  # seconds
    x_goals: float | None  # goals expected against
    goals_against: int
    shots_against: int
    save_pct: float | None
    unblocked_shot_attempts: int
    rebounds: int
    x_rebounds: int
    x_on_goal: float | None
    x_play_stopped: float | None
    play_stopped: int
    low_danger_shots: int
    medium_danger_shots: int
    high_danger_shots: int
    low_danger_x_goals: float | None
    medium_danger_x_goals: float | None
    high_danger_x_goals: float | None
    low_danger_goals: int
    medium_danger_goals: int
    high_danger_goals: int
    blocked_shot_attempts: int
    penalty_minutes: int
    penalties: int
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class SeriesTeam:
    """A team competing in a playoff series (seed info)."""

    id: int
    abbrev: str
    name: str = ""
    wins: int | None = None
    logo: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class PlayoffSeries:
    """A playoff series between two seeds (first round through final)."""

    series_letter: str  # "A"-"E" style letter
    round_number: int
    round_label: str = ""
    top_seed: SeriesTeam | None = None
    bottom_seed: SeriesTeam | None = None
    top_seed_rank: int | None = None
    bottom_seed_rank: int | None = None
    needed_to_win: int | None = None
    winning_team_id: int | None = None
    losing_team_id: int | None = None
    series_url: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class Play:
    """A single play-by-play event."""

    event_id: int
    period: int
    period_type: str
    time_in_period: str
    time_remaining: str
    type_code: int
    type_desc_key: str
    situation_code: str
    sort_order: int
    details: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)
