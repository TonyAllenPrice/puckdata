"""MoneyPuck provider tests — all data comes from CSV fixtures, no network."""

import pytest


def test_skater_stats_defaults_to_all_situation(moneypuck):
    client, _ = moneypuck
    rows = client.skater_stats(season=2025)
    assert len(rows) == 4
    assert {r.situation for r in rows} == {"all"}
    # Sorted by points desc: McDavid (138) first.
    top = rows[0]
    assert top.name == "Connor McDavid"
    assert top.team == "EDM"
    assert top.position == "C"
    assert top.player_id == 8478402
    assert top.games_played == 82
    assert top.goals == 48
    assert top.assists == 90  # 57 primary + 33 secondary
    assert top.points == 138
    assert top.x_goals == pytest.approx(43.6)
    assert top.shots_on_goal == 307
    assert top.corsi_pct == pytest.approx(0.59)
    assert top.fenwick_pct == pytest.approx(0.6)
    assert top.xgoals_pct == pytest.approx(0.62)
    assert top.high_danger_x_goals == pytest.approx(19.86)
    assert top.faceoff_win_pct == pytest.approx(457 / 923)
    assert top.raw["I_F_points"] == "138.0"


def test_skater_stats_situation_and_filters(moneypuck):
    client, _ = moneypuck
    assert len(client.skater_stats(season=2025, situation="5on5")) == 4
    team = client.skater_stats(season=2025, team="EDM")
    assert [r.name for r in team] == ["Connor McDavid"]
    defense = client.skater_stats(season=2025, position="D")
    assert [r.name for r in defense] == ["Cale Makar"]
    forwards = client.skater_stats(season=2025, position="forward")
    assert len(forwards) == 3
    with pytest.raises(ValueError, match="Unknown position"):
        client.skater_stats(season=2025, position="goalie")


def test_goalie_stats(moneypuck):
    client, _ = moneypuck
    rows = client.goalie_stats(season=2025)
    assert len(rows) == 3
    vas = next(r for r in rows if r.name == "Andrei Vasilevskiy")
    assert vas.player_id == 8476883
    assert vas.team == "TBL"
    assert vas.games_played == 58
    assert vas.x_goals == pytest.approx(156.74)
    assert vas.goals_against == 132
    assert vas.shots_against == 1485
    assert vas.save_pct == pytest.approx(1 - 132 / 1485)
    assert vas.high_danger_shots == 160
    assert vas.blocked_shot_attempts == 770
    assert vas.penalty_minutes == 11
    # Sorted by shots against desc.
    assert rows[0].shots_against >= rows[-1].shots_against


def test_playoffs_use_separate_endpoint(moneypuck):
    client, calls = moneypuck
    rows = client.skater_stats(season=2025, playoffs=True)
    assert len(rows) == 5
    assert {r.name for r in rows} >= {"Taylor Hall", "Cutter Gauthier"}
    assert any("/playoffs/" in c for c in calls)


def test_csv_is_cached(moneypuck):
    client, calls = moneypuck
    client.skater_stats(season=2025)
    client.skater_stats(season=2025, team="EDM")
    client.skater_stats(season=2025, situation="5on5")
    assert calls.count("/moneypuck/playerData/seasonSummary/2025/regular/skaters.csv") == 1
