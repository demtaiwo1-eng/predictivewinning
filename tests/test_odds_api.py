import pytest
from predictivewinning.odds_api import TheOddsAPI, OddsAPIError


def test_api_key_required_without_network(monkeypatch):
    monkeypatch.delenv("THE_ODDS_API_KEY", raising=False)
    with pytest.raises(OddsAPIError, match="THE_ODDS_API_KEY"):
        TheOddsAPI()


def test_catalog_discovery_requires_exact_league_and_country():
    client = object.__new__(TheOddsAPI)
    client._get = lambda path: ([
        {"key": "soccer_italy_serie_b", "title": "Italy Serie B", "group": "Italy", "active": True},
        {"key": "soccer_italy_serie_a", "title": "Italy Serie A", "group": "Italy", "active": True},
        {"key": "soccer_england_national_league", "title": "National League", "group": "England", "active": True},
        {"key": "soccer_scotland_premiership", "title": "Premiership", "group": "Scotland", "active": True},
    ], {"x-requests-used": "1"})
    result = client.discover_competitions()
    assert result["competitions"]["ITA_2_serie_b"][0]["sport_key"] == "soccer_italy_serie_b"
    assert result["competitions"]["ENG_5_national_league"][0]["sport_key"] == "soccer_england_national_league"
    assert result["competitions"]["SCO_1_premiership"][0]["sport_key"] == "soccer_scotland_premiership"
    assert result["competitions"]["AUT_1_bundesliga"] == []
    assert result["competitions"]["NED_1_eredivisie"] == []


def test_totals_are_marked_incompatible_with_first_half_gate():
    client = object.__new__(TheOddsAPI)
    client.regions = "uk,eu"
    client._get = lambda path, params: ([{
        "id": "provider-event-1", "sport_key": "soccer_italy_serie_b",
        "sport_title": "Italy Serie B", "commence_time": "2026-12-08T19:00:00Z",
        "home_team": "Home", "away_team": "Away",
        "bookmakers": [{
            "key": "book-x", "title": "Book X", "last_update": "2026-12-07T20:00:00Z",
            "markets": [{
                "key": "totals", "last_update": "2026-12-07T20:00:00Z",
                "outcomes": [
                    {"name": "Over", "price": 2.9, "point": 2.5},
                    {"name": "Under", "price": 1.4, "point": 2.5},
                ],
            }],
        }],
    }], {"x-requests-used": "2", "x-requests-remaining": "498"})
    result = client.fetch_featured_totals("soccer_italy_serie_b")
    market = result["events"][0]["bookmakers"][0]["markets"][0]
    assert market["outcomes"][0]["decimal_odds"] == 2.9
    assert market["model_market_compatible"] is False
    assert result["booking_code"] is None
    assert result["wager_placed"] is False
