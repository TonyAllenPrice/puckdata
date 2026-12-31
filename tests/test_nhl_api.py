"""End-to-end provider tests against recorded fixtures (no network)."""

from puckdata.nhl.client import NHLClient


def test_teams_current_season_filters_by_standings(nhl):
    client, _ = nhl
    teams = client.teams()
    # standings fixture has CAR and TOR; team fixture has TOR, UTA(x2), QUE, MTL
    assert [t.abbrev for t in teams] == ["TOR"]


def test_teams_include_defunct_dedupes_abbrevs(nhl):
    client, _ = nhl
    teams = client.teams(include_defunct=True)
    abbrevs = [t.abbrev for t in teams]
    assert sorted(abbrevs) == ["MTL", "QUE", "TOR", "UTA"]  # UTA appears once
    mammoth = next(t for t in teams if t.abbrev == "UTA")
    assert mammoth.name == "Utah Mammoth"


def test_teams_past_season_uses_schedule_detection(nhl):
    client, _ = nhl
    # every fixture schedule is non-empty, so all fixture abbrevs are "active"
    teams = client.teams(season=2025)
    assert len(teams) == 4


def test_standings(nhl):
    client, _ = nhl
    s = client.standings()
    assert [x.team_abbrev for x in s] == ["CAR", "TOR"]
    car = s[0]
    assert car.team_id != 0 or car.team_abbrev == "CAR"


def test_schedule_team(nhl):
    client, _ = nhl
    games = client.schedule(team="TOR")
    assert len(games) == 3
    assert games[0].home is not None and games[0].away is not None


def test_games_single_date(nhl):
    client, _ = nhl
    games = client.games(date="2026-12-29")
    assert len(games) == 2
    assert games[0].home.score == games[0].raw["homeTeam"]["score"]


def test_games_date_range_dedupes(nhl):
    client, _ = nhl
    games = client.games(start="2026-12-28", end="2026-12-29")
    # both days return the same fixture games; ids must dedupe
    assert len({g.id for g in games}) == len(games)


def test_roster(nhl):
    client, _ = nhl
    players = client.roster(team="TOR")
    assert len(players) == 4  # 2 forwards + 1 defenseman + 1 goalie
    assert all(p.team_abbrev == "TOR" for p in players)
    assert any(p.sweater_number for p in players)


def test_skater_stats(nhl):
    client, _ = nhl
    stats = client.skater_stats()
    assert len(stats) == 4
    assert stats[0].name  # sorted by points desc
    assert stats[0].points >= stats[1].points


def test_goalie_stats(nhl):
    client, _ = nhl
    stats = client.goalie_stats()
    assert len(stats) == 2
    assert stats[0].wins >= stats[1].wins


def test_player_game_log(nhl):
    client, _ = nhl
    log = client.player_game_log(player_id=8478402)
    assert len(log) == 3
    assert log[0].game_id > 0


def test_box_score(nhl):
    client, _ = nhl
    bs = client.box_score(game_id=1)
    assert bs.game_id == 1
    assert len(bs.home) == 6 and len(bs.away) == 6  # 2 per group x 3 groups
    assert bs.home[0].player_id > 0


def test_play_by_play(nhl):
    client, _ = nhl
    plays = client.play_by_play(game_id=1)
    assert len(plays) == 10
    assert plays[0].type_desc_key


def test_cache_hit_avoids_refetch(nhl):
    client, calls = nhl
    client.standings()
    client.standings()
    assert calls.count("/v1/standings/now") == 1


def test_offline_serves_cache(tmp_path):
    from puckdata.config import Settings
    from puckdata.core.cache import Cache
    from puckdata.core.errors import OfflineCacheMiss

    settings = Settings(cache_dir=tmp_path, min_request_interval=0, retries=0, offline=True)
    client = NHLClient(settings=settings, cache=Cache(settings))
    client.cache.set("NHL", "standings", {"season": "x", "date": "now"}, {"standings": []}, None)
    # _cached path via a stub fetcher that must never run
    assert client._cached("standings", {"season": "x", "date": "now"}, None, lambda iv: 1 / 0) == {
        "standings": []
    }
    with __import__("pytest").raises(OfflineCacheMiss):
        client._cached("missing", {}, None, lambda iv: 1 / 0)


def test_playoff_series_carousel(nhl):
    client, _ = nhl
    series = client.playoff_series(season=2025)
    assert len(series) == 2
    s = series[0]
    assert s.series_letter == "A"
    assert s.round_number == 1
    assert s.top_seed.abbrev == "BUF" and s.bottom_seed.abbrev == "BOS"
    assert s.top_seed.wins == 4


def test_playoff_bracket(nhl):
    client, _ = nhl
    series = client.playoff_bracket(season=2025)
    assert len(series) == 2
    s = series[0]
    assert s.top_seed.name == "Buffalo Sabres"
    assert s.top_seed_rank == 1
    assert s.bottom_seed_rank == 4
    assert s.top_seed.wins == 4


def test_series_schedule(nhl):
    client, _ = nhl
    games = client.series_schedule(season=2025, series="A")
    assert len(games) == 3
    g = games[0]
    assert g.home.abbrev == "BUF" and g.home.score == 4
    assert g.away.abbrev == "BOS" and g.away.score == 3
    assert g.game_type == 3


def test_realtime_skater_stats(nhl):
    client, _ = nhl
    stats = client.realtime_skater_stats()
    assert len(stats) == 3
    s = stats[0]
    assert s.name == "Martin Pospisil"
    assert s.hits == 193 and s.hits_per_60 > 0
    assert s.takeaways == 13 and s.giveaways == 21
    assert s.blocked_shots == 16 and s.missed_shots == 24


def test_playoff_stats(nhl):
    client, _ = nhl
    stats = client.skater_stats(playoffs=True)
    assert len(stats) == 4
