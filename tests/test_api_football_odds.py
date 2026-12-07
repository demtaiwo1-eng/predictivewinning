from datetime import datetime, timedelta, timezone
from predictivewinning.api_football_odds import APIFootballClient


def test_resolve_competition_requires_odds_coverage():
    client = APIFootballClient(api_key="test", opener=lambda *a, **k: None)
    client.get = lambda path, params=None: {
        "response": [{
            "league": {"id": 136, "name": "Serie B"},
            "country": {"name": "Italy"},
            "seasons": [{"year": 2026, "coverage": {"odds": True}}],
        }]
    }
    result = client.resolve_competition(
        {"key": "ITA_2_serie-b", "name": "Serie B", "country": "Italy"}, 2026
    )
    assert result["league_id"] == 136
    assert result["odds_coverage"] is True


def test_normalizer_preserves_provider_ids_and_marks_non_bookable():
    client = APIFootballClient(api_key="test", opener=lambda *a, **k: None)
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    competition = {"competition": "SCO_1_premiership", "country": "Scotland"}
    payload = {"response": [{
        "fixture": {"id": 777, "date": future, "status": {"short": "NS"}},
        "league": {"name": "Premiership"},
        "update": datetime.now(timezone.utc).isoformat(),
        "bookmakers": [{
            "id": 8, "name": "Bet365",
            "bets": [{"id": 42, "name": "Goals Over/Under - 1st Half", "values": [
                {"value": "Over 0.5", "odd": "3.10"},
                {"value": "Under 0.5", "odd": "1.25"},
                {"value": "Over 1.5", "odd": "4.40"},
            ]}],
        }],
    }]}
    fixture_index = {"777": {
        "fixture": {"id": 777, "date": future, "status": {"short": "NS"}},
        "teams": {"home": {"name": "Celtic"}, "away": {"name": "Hearts"}},
    }}
    rows = client.normalize_odds_response(payload, competition, fixture_index)
    assert len(rows) == 1
    assert rows[0]["id"] == "api-football:777"
    assert rows[0]["competition"] == "SCO_1_premiership"
    assert len(rows[0]["markets"]) == 3
    assert rows[0]["markets"][0]["market_id"] == "42"
    assert rows[0]["markets"][0]["outcome_id"] == "Over 0.5"
    assert rows[0]["markets"][0]["booking_compatible"] is False


def test_coverage_false_does_not_fetch_odds():
    client = APIFootballClient(api_key="test", opener=lambda *a, **k: None)
    client.resolve_competition = lambda item, season: {
        "competition": item["key"], "odds_coverage": False, "status": "odds_not_covered"
    }
    client.get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not request odds"))
    result = client.fetch_all()
    assert result["fixture_count"] == 0
    assert all(not row["odds_coverage"] for row in result["coverage"])
    assert result["booking_compatible"] is False
