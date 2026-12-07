"""Permitted reference odds feed using The Odds API v4.

This connector is a price-discovery/reconciliation source, not a SportyBet
booking adapter. It deliberately requests only documented featured totals.
Its full-time totals are NOT interchangeable with the model's validated
first-half-goals gates. No share-code or wagering operation exists here.
"""
from __future__ import annotations
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_URL = "https://api.the-odds-api.com/v4"
# Match on provider-displayed titles, never guessed provider sport keys.
COMPETITION_ALIASES = {
    "ITA_2_serie_b": ("serie b", "italy"),
    "AUT_1_bundesliga": ("bundesliga", "austria"),
    "ENG_5_national_league": ("national league", "england"),
    "NED_1_eredivisie": ("eredivisie", "netherlands"),
    "SCO_1_premiership": ("premiership", "scotland"),
}


class OddsAPIError(RuntimeError):
    pass


class TheOddsAPI:
    def __init__(self, api_key=None, regions="uk,eu", timeout=20):
        self.api_key = api_key or os.getenv("THE_ODDS_API_KEY")
        if not self.api_key:
            raise OddsAPIError("THE_ODDS_API_KEY is not configured")
        self.regions = regions
        self.timeout = timeout

    def _get(self, path, params=None):
        query = dict(params or {})
        query["apiKey"] = self.api_key
        url = BASE_URL + path + "?" + urllib.parse.urlencode(query)
        request = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": "PredictiveWinning/1.0 (odds reconciliation)",
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
                headers = dict(response.headers.items())
        except Exception as exc:
            raise OddsAPIError(f"The Odds API request failed: {exc}") from exc
        if not isinstance(payload, (dict, list)):
            raise OddsAPIError("The Odds API returned an unexpected payload")
        return payload, headers

    def discover_competitions(self):
        sports, headers = self._get("/sports")
        if not isinstance(sports, list):
            raise OddsAPIError("The Odds API sports catalogue is not a list")
        found = {}
        for competition, (league_token, country_token) in COMPETITION_ALIASES.items():
            matches = []
            for sport in sports:
                title = str(sport.get("title") or "").casefold()
                key = str(sport.get("key") or "")
                group = str(sport.get("group") or "").casefold()
                if league_token in title and country_token in (title + " " + group):
                    matches.append({
                        "sport_key": key,
                        "sport_title": sport.get("title"),
                        "active": sport.get("active") is True,
                        "has_outrights": sport.get("has_outrights") is True,
                    })
            found[competition] = matches
        return {
            "source": "The Odds API v4",
            "source_url": "https://the-odds-api.com/liveapi/guides/v4/",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "competitions": found,
            "requests_used": headers.get("x-requests-used"),
            "requests_remaining": headers.get("x-requests-remaining"),
        }

    def fetch_featured_totals(self, sport_key):
        events, headers = self._get(
            f"/sports/{urllib.parse.quote(sport_key, safe='')}/odds",
            {"regions": self.regions, "markets": "totals", "oddsFormat": "decimal",
             "dateFormat": "iso"},
        )
        if not isinstance(events, list):
            raise OddsAPIError("The Odds API odds response is not a list")
        normalized = []
        for event in events:
            bookmakers = []
            for bookmaker in event.get("bookmakers") or []:
                markets = []
                for market in bookmaker.get("markets") or []:
                    if market.get("key") != "totals":
                        continue
                    outcomes = []
                    for outcome in market.get("outcomes") or []:
                        try:
                            price = float(outcome.get("price"))
                            point = float(outcome.get("point"))
                        except (TypeError, ValueError):
                            continue
                        if price <= 1:
                            continue
                        outcomes.append({
                            "selection": outcome.get("name"),
                            "line": point,
                            "decimal_odds": price,
                            "outcome_reference": outcome.get("name"),
                        })
                    markets.append({
                        "market_key": "totals",
                        "market_name": "Full-time total goals",
                        "market_last_update": market.get("last_update"),
                        "outcomes": outcomes,
                        "model_market_compatible": False,
                        "incompatibility_reason": (
                            "The currently passing independent model gates are "
                            "first-half total goals, not full-time totals."
                        ),
                    })
                if markets:
                    bookmakers.append({
                        "bookmaker_key": bookmaker.get("key"),
                        "bookmaker_title": bookmaker.get("title"),
                        "bookmaker_last_update": bookmaker.get("last_update"),
                        "markets": markets,
                    })
            normalized.append({
                "source_event_id": event.get("id"),
                "sport_key": event.get("sport_key"),
                "sport_title": event.get("sport_title"),
                "commence_time": event.get("commence_time"),
                "home_team": event.get("home_team"),
                "away_team": event.get("away_team"),
                "bookmakers": bookmakers,
            })
        return {
            "source": "The Odds API v4",
            "sport_key": sport_key,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "events": normalized,
            "event_count": len(normalized),
            "requests_used": headers.get("x-requests-used"),
            "requests_remaining": headers.get("x-requests-remaining"),
            "selection_status": "reference_prices_only_no_model_market_match",
            "booking_code": None,
            "wager_placed": False,
        }
