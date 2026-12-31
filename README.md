# puckdata

Multi-league hockey data library for Python. Pulls from public hockey data
feeds, normalizes the results into typed dataclasses, and caches everything
locally (SQLite) so repeat queries are instant and work offline.

## Install

```bash
pip install -e .            # core
pip install -e ".[dataframe]"  # + pandas for DataFrame output
```

## Usage

```python
import puckdata as pd

# Teams, standings, schedules — all cached locally
t = pd.teams()                       # teams active in the current season
t = pd.teams(season=2015)            # teams that played in 2015-16
t_all = pd.teams(include_defunct=True)  # every franchise record (62->61 unique)
s = pd.standings()                   # current standings
s2025 = pd.standings(season=2025)    # 2025-26 season

games = pd.schedule(team="TOR")      # full Maple Leafs season schedule
today = pd.games()                   # today's games
week = pd.games(start="2026-12-27", end="2026-01-02")  # date range
```

### Players and game data

```python
pd.roster(team="TOR")                          # team roster
pd.roster()                                    # all active teams' rosters
pd.skater_stats()                              # all skaters, current season
pd.skater_stats(season=2025, position="C")     # centers only
pd.goalie_stats(team="VGK")                    # goalies
pd.player_game_log(player_id=8478402)          # McDavid's game-by-game log
pd.box_score(game_id=2026020626)               # box score for one game
pd.play_by_play(game_id=2026020626)            # play-by-play
```

`position` accepts `C`, `L`, `RW`, `D`, `F`/`forward` (all forwards), or
`skater` (everyone). Player ids come from rosters, stats, or box scores.

Every function accepts `league="NHL"` (currently the only implemented league;
PWHL/AHL are planned).

### Bulk season sync

```python
pd.sync(season=2026)          # downloads the whole league schedule once
pd.sync(team="TOR")           # or a single team
```

After syncing, all queries are served from the local cache.

### DataFrames

Functions return `ModelList`s — lists of dataclasses with a `.to_dataframe()`
method (requires the `dataframe` extra: `pip install puckdata[dataframe]`):

```python
df = pd.standings().to_dataframe()
```

Each model also keeps the raw upstream payload in its `.raw` field.

### Configuration

Everything is configurable, with sensible defaults:

```python
pd.configure(
    cache_dir="~/hockey-data",   # default: ~/.cache/puckdata (or $PUCKDATA_CACHE_DIR)
    min_request_interval=1.0,    # seconds between requests (rate limiting)
    rate_limits={"score": 60},   # per-resource overrides (see below)
    offline=True,                # serve cache only, never hit the network
    use_cache=False,             # live mode: always fetch, never write to disk
)
```

`rate_limits` sets a minimum number of seconds between requests for a given
resource (e.g. `"score"`, `"standings"`, `"club-schedule-season"`). Resources
not listed fall back to `min_request_interval`. The `"score"` endpoint defaults
to 15s since it's typically polled for live scores; set it to `0` to disable
the delay for a resource.

Offline mode serves cached data even past its freshness window, and raises
`OfflineCacheMiss` for anything not yet downloaded.

## Data sources

- **NHL**: `api-web.nhle.com` (schedules, scores, standings) and
  `api.nhle.com/stats` (team metadata). Unofficial endpoints — no key
  required, but undocumented; all responses are cached aggressively.
- **PWHL** *(planned)*: HockeyTech feed + Firebase live data.
- **AHL** *(planned)*: HockeyTech feed.

## Supported leagues

Current support: **NHL**.

Planned: **PWHL**, **AHL**. Looking for free data sources for **KHL** and
**NCAA** — reach out if you know of one.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
```

## AI Notice

This project was created with the assistance of AI coding tools. The initial implementation, documentation, and structure were generated with AI assistance to accelerate development and ensure best practices.
