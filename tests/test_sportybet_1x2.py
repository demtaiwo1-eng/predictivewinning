from predictivewinning.jackpot_approval import normalize_sportybet_1x2_market
from predictivewinning.sportybet import SportyBetClient
from scripts.capture_jackpot_1x2_snapshot import main as capture_jackpot_snapshot
import sys
import pytest


def _client_with_result_market():
    client = SportyBetClient()
    def response(path, method="GET", payload=None, retries=2):
        return {"data": {"tournaments": [{
            "name": "Premier League", "categoryName": "England",
            "events": [{
                "eventId": "sr:match:123", "homeTeamName": "Home FC",
                "awayTeamName": "Away FC", "estimateStartTime": 2000000000000,
                "matchStatus": "not start", "markets": [{
                    "id": 1, "desc": "1X2", "status": "OPEN", "outcomes": [
                        {"id": 1, "desc": "1", "odds": "2.20", "isActive": 1},
                        {"id": 2, "desc": "X", "odds": "3.40", "isActive": 1},
                        {"id": 3, "desc": "2", "odds": "3.60", "isActive": 1},
                    ],
                }],
            }],
        }]}}
    client._request = response
    return client


def test_result_market_id_one_is_exposed_only_when_explicitly_requested():
    client = _client_with_result_market()
    default_snapshot = client.get_fixtures(max_pages=1, page_size=20)
    assert default_snapshot["fixtures"][0]["markets"] == []
    result_snapshot = client.get_fixtures(max_pages=1, page_size=20, market_ids=["1"])
    market = result_snapshot["fixtures"][0]["markets"][0]
    assert market["market_id"] == "1"
    assert market["active"] is True
    assert [x["outcome_id"] for x in market["outcomes"]] == ["1", "2", "3"]


def test_normalizer_requires_verified_sportybet_full_time_1x2_taxonomy():
    market = _client_with_result_market().get_fixtures(
        max_pages=1, page_size=20, market_ids=["1"]
    )["fixtures"][0]["markets"][0]
    normalized = normalize_sportybet_1x2_market(
        market, event_id="sr:match:123",
        captured_at="2026-12-12T12:00:00+00:00",
    )
    assert normalized is not None
    assert normalized["market_type"] == "1X2"
    assert normalized["taxonomy_verified"] is True
    assert {x["outcome_id"]: x["outcome"] for x in normalized["outcomes"]} == {
        "1": "home", "2": "draw", "3": "away"
    }


def test_normalizer_rejects_wrong_market_id_or_inconsistent_outcome_mapping():
    market = _client_with_result_market().get_fixtures(
        max_pages=1, page_size=20, market_ids=["1"]
    )["fixtures"][0]["markets"][0]
    wrong_market = dict(market, market_id="18")
    assert normalize_sportybet_1x2_market(
        wrong_market, event_id="sr:match:123",
        captured_at="2026-12-12T12:00:00+00:00",
    ) is None
    wrong_outcomes = dict(market, outcomes=[
        dict(market["outcomes"][0]),
        dict(market["outcomes"][1], name="2"),
        dict(market["outcomes"][2], name="X"),
    ])
    assert normalize_sportybet_1x2_market(
        wrong_outcomes, event_id="sr:match:123",
        captured_at="2026-12-12T12:00:00+00:00",
    ) is None

def test_live_sportybet_capture_is_double_locked_before_client_creation(monkeypatch):
    monkeypatch.delenv("SPORTYBET_BIZCODE_19411_CLEARED", raising=False)
    monkeypatch.setattr(sys, "argv", ["capture_jackpot_1x2_snapshot"])
    with pytest.raises(SystemExit, match="Blocked"):
        capture_jackpot_snapshot()
