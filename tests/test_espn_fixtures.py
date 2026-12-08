from datetime import datetime, timezone

from predictivewinning.espn_fixtures import _event_to_fixture, predict_fixture_markets


def test_espn_event_is_normalized_to_upcoming_fixture():
    event = {
        "id": "123",
        "date": "2027-01-10T15:00:00Z",
        "competitions": [{
            "startDate": "2027-01-10T15:00:00Z",
            "status": {"type": {"state": "pre", "completed": False}},
            "competitors": [
                {"homeAway": "home", "team": {"displayName": "Home FC"}},
                {"homeAway": "away", "team": {"displayName": "Away FC"}},
            ],
        }],
    }
    fixture = _event_to_fixture(event, "eng.3", "ENG_3_league-one", "England")
    assert fixture["event_id"] == "123"
    assert fixture["home"] == "Home FC"
    assert fixture["away"] == "Away FC"
    assert fixture["league"] == "ENG_3_league-one"
    assert fixture["markets"] == []
    assert fixture["market_data_available"] is False


def test_completed_event_is_not_a_future_fixture():
    event = {
        "id": "123",
        "date": "2027-01-10T15:00:00Z",
        "competitions": [{
            "startDate": "2027-01-10T15:00:00Z",
            "status": {"type": {"state": "post", "completed": True}},
            "competitors": [
                {"homeAway": "home", "team": {"displayName": "Home FC"}},
                {"homeAway": "away", "team": {"displayName": "Away FC"}},
            ],
        }],
    }
    assert _event_to_fixture(event, "eng.3", "ENG_3_league-one", "England") is None


def test_fixture_predictions_are_research_only_without_market_ids_or_odds():
    class Model:
        def predict(self, competition, home, away, country=None):
            return {
                "corners_over_8_5": 0.61,
                "market_gates": {
                    "corners_over_8_5": {
                        "passed": False, "test_matches": 40,
                        "calibration_matches": 37, "ece": 0.25,
                    }
                },
                "team_sample": {"home": 12, "away": 10},
            }

    snapshot = {
        "source": "ESPN",
        "fixtures": [{
            "event_id": "123", "home": "Home FC", "away": "Away FC",
            "league": "ENG_3_league-one", "country": "England",
            "kickoff": "2027-01-10T15:00:00+00:00",
        }],
    }
    rows = predict_fixture_markets(snapshot, Model())
    assert len(rows) == 1
    assert rows[0]["model_probability"] == 0.61
    assert rows[0]["validation_status"] == "validation_pending"
    assert rows[0]["odds"] is None
    assert rows[0]["market_id"] is None
    assert rows[0]["is_bet"] is False
