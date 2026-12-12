from datetime import datetime, timezone
import json
import urllib.request

from predictivewinning.espn_fixtures import ESPNFixtureClient, _event_to_fixture, predict_fixture_markets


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

def test_espn_league_catalogue_discovers_worldwide_slugs(monkeypatch):
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"items": [
                {"$ref": "http://sports.core.api.espn.com/v2/sports/soccer/leagues/eng.1?lang=en"},
                {"$ref": "http://sports.core.api.espn.com/v2/sports/soccer/leagues/nga.1?lang=en"},
                {"$ref": "http://sports.core.api.espn.com/v2/sports/soccer/leagues/bra.1?lang=en"},
            ]}).encode("utf-8")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: Response())
    assert ESPNFixtureClient()._discover_league_slugs() == ["eng.1", "nga.1", "bra.1"]


def test_dynamic_fixture_discovery_preserves_model_mapped_and_research_only_competitions():
    class Client(ESPNFixtureClient):
        def _discover_league_slugs(self):
            return ["eng.1", "nga.1", "future.unknown"]
        def _get(self, league_slug, dates):
            return {"events": [{
                "id": "event-" + league_slug,
                "date": "2027-01-10T15:00:00Z",
                "competitions": [{
                    "startDate": "2027-01-10T15:00:00Z",
                    "status": {"type": {"state": "pre", "completed": False}},
                    "competitors": [
                        {"homeAway": "home", "team": {"displayName": "Home " + league_slug}},
                        {"homeAway": "away", "team": {"displayName": "Away " + league_slug}},
                    ],
                }],
            }]}
    snapshot = Client().get_fixtures(days=14, now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert snapshot["league_count"] == 3
    assert snapshot["fixture_count"] == 3
    competitions = {x["source_competition"]: x["league"] for x in snapshot["fixtures"]}
    assert competitions["eng.1"] == "ENG_1_premier-league"
    assert competitions["nga.1"] == "NGA_1_premier-football-league"
    assert competitions["future.unknown"] == "ESPN_FUTURE_UNKNOWN"

def test_unknown_dynamic_league_does_not_trigger_expensive_day_by_day_fallback():
    from predictivewinning.espn_fixtures import FixtureFeedError
    class Client(ESPNFixtureClient):
        calls = 0
        def _discover_league_slugs(self):
            return ["unknown.cup"]
        def _get(self, league_slug, dates):
            self.calls += 1
            raise FixtureFeedError("ESPN HTTP 400 for unknown.cup")
    client = Client()
    try:
        client.get_fixtures(days=14, now=datetime(2027, 1, 1, tzinfo=timezone.utc))
    except FixtureFeedError:
        pass
    else:
        raise AssertionError("No-fixture result should fail closed when all scoreboards fail.")
    assert client.calls == 1
