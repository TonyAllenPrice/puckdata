"""Name-based player search tests (fixture-backed, no network)."""

import pytest

from puckdata.config import Settings
from puckdata.core.player_index import PlayerIndex, normalize_name


def test_normalize_name_strips_accents_and_punctuation():
    assert normalize_name("Stützle") == ("stutzle", "stutzle", "")
    assert normalize_name("Tim Stützle") == ("tim stutzle", "tim", "stutzle")
    assert normalize_name("D'Arcy") == ("d arcy", "d", "arcy")
    assert normalize_name("A.J. Greer") == ("a j greer", "a", "j greer")
    assert normalize_name("  Connor   McDavid ") == ("connor mcdavid", "connor", "mcdavid")


def test_index_memory_mode_when_cache_disabled(tmp_path):
    idx = PlayerIndex(Settings(cache_dir=tmp_path, use_cache=False))
    idx.upsert("NHL", 2026, [{"player_id": 1, "name": "A Player", "team": "TOR", "position": "C"}])
    assert idx.has_season("NHL", 2026)
    assert idx.seasons("NHL") == {2026}
    rows = idx.rows("NHL")
    assert rows[0]["norm_last"] == "player"
    # upsert replaces by (player_id, team)
    idx.upsert("NHL", 2026, [{"player_id": 1, "name": "A Player", "team": "TOR", "position": "C"}])
    assert len(idx.rows("NHL")) == 1


def test_find_player_by_last_name(nhl):
    client, _ = nhl
    rows = client.find_player(last="tkachuk")
    assert {p.name for p in rows} == {"Matthew Tkachuk", "Brady Tkachuk"}


def test_find_player_disambiguates_with_first_team_position(nhl):
    client, _ = nhl
    brady = client.find_player(last="tkachuk", first="brady")
    assert [p.name for p in brady] == ["Brady Tkachuk"]
    assert brady[0].team_abbrev == "OTT"
    assert brady[0].position == "C"

    matthew = client.find_player(last="tkachuk", team="FLA")
    assert [p.name for p in matthew] == ["Matthew Tkachuk"]

    goalies = client.find_player(query="a", position="G")
    assert {p.name for p in goalies} == {"Andrei Vasilevskiy", "Karel Vejmelka"}


def test_find_player_query_tokens_any_order(nhl):
    client, _ = nhl
    for q in ("mcdavid", "connor mcdavid", "mcdavid connor", "Connor McDavid!"):
        rows = client.find_player(query=q)
        assert [p.name for p in rows] == ["Connor McDavid"]
        assert rows[0].id == 8478402


def test_find_player_requires_name(nhl):
    client, _ = nhl
    with pytest.raises(ValueError, match="requires a name"):
        client.find_player()


def test_find_player_index_persists_across_calls(nhl):
    client, calls = nhl
    client.find_player(last="mcdavid")
    n_calls = len(calls)
    client.find_player(last="mcdavid")
    client.find_player(last="tkachuk", team="OTT")
    # second searches hit the player index, not the stats endpoints again
    assert len(calls) == n_calls
