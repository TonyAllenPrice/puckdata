from puckdata.core.models import Game, Team, to_dataframe
from puckdata.nhl.client import NHLClient, season_id


def test_season_id():
    assert season_id(2025) == "20252026"
    assert season_id() in {f"{y}{y + 1}" for y in (2025, 2026)}


def test_to_team():
    t = NHLClient._to_team({"id": 1, "fullName": "Toronto Maple Leafs", "triCode": "TOR"})
    assert t == Team(id=1, name="Toronto Maple Leafs", abbrev="TOR")


def test_to_team_localized_name():
    t = NHLClient._to_team({"id": 1, "fullName": {"default": "Montréal Canadiens"}})
    assert t.name == "Montréal Canadiens"


def test_to_standing():
    s = NHLClient._to_standing(
        {
            "teamAbbrev": {"default": "TOR"},
            "teamName": {"default": "Toronto Maple Leafs"},
            "gamesPlayed": 10,
            "wins": 7,
            "losses": 2,
            "otLosses": 1,
            "points": 15,
            "divisionSequence": 3,
            "conferenceSequence": 2,
        },
        {"TOR": 10},
    )
    assert s.team_id == 10
    assert s.team_abbrev == "TOR"
    assert s.points == 15
    assert s.division_rank == 3


def test_to_game():
    g = NHLClient._to_game(
        {
            "id": 123,
            "gameDate": "2026-01-01T23:00:00Z",
            "gameType": 2,
            "gameState": "FINAL",
            "homeScore": 4,
            "awayScore": 2,
            "homeTeam": {"id": 1, "name": "Home", "abbrev": "HOM"},
            "awayTeam": {"id": 2, "name": "Away", "abbrev": "AWY"},
            "venue": {"default": "Arena"},
        }
    )
    assert isinstance(g, Game)
    assert g.home is not None and g.home.score == 4
    assert g.away is not None and g.away.score == 2
    assert g.venue == "Arena"
    assert g.state == "FINAL"


def test_to_dataframe():
    df = to_dataframe([Team(id=1, name="A", abbrev="AAA")])
    assert list(df.columns) == [
        "id",
        "name",
        "abbrev",
        "location",
        "division",
        "conference",
        "logo",
        "franchise_id",
        "raw",
    ]
    assert df.loc[0, "abbrev"] == "AAA"


def test_to_dataframe_empty():

    assert to_dataframe([]).empty


def test_model_list_to_dataframe():
    from puckdata.core.models import ModelList

    ml = ModelList([Team(id=1, name="A", abbrev="AAA")])
    assert ml.to_dataframe().loc[0, "abbrev"] == "AAA"
