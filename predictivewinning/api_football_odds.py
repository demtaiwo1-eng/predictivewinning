"""API-Football pre-match odds adapter for internal research and source comparison.

Pre-match odds refresh on an approximately three-hour cadence; the shortlist
builder applies a stricter four-hour per-price age check.

This adapter does not create SportyBet IDs. Its provider fixture/bet/value identifiers
are deliberately marked non-bookable. Before using these odds in a betting product,
confirm any additional rights required by API-SPORTS terms.
"""
from __future__ import annotations
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

BASE_URL = "https://v3.football.api-sports.io"
SEASON = int(os.getenv("API_FOOTBALL_SEASON", "2026"))
COMPETITIONS = (
    {"key": "ITA_2_serie-b", "name": "Serie B", "country": "Italy"},
    {"key": "AUT_1_bundesliga", "name": "Bundesliga", "country": "Austria"},
    {"key": "ENG_5_national-league", "name": "National League", "country": "England"},
    {"key": "NED_1_eredivisie", "name": "Eredivisie", "country": "Netherlands"},
    {"key": "SCO_1_premiership", "name": "Premiership", "country": "Scotland"},
)

class APIFootballError(RuntimeError):
    pass

class APIFootballClient:
    def __init__(self, api_key=None, opener=None):
        self.api_key = api_key or os.getenv("API_FOOTBALL_KEY")
        if not self.api_key:
            raise APIFootballError("API_FOOTBALL_KEY is required; no live odds were requested.")
        self.opener = opener or urllib.request.urlopen

    def get(self, path, params=None):
        query = urllib.parse.urlencode(params or {})
        url = BASE_URL + "/" + path.lstrip("/") + (("?" + query) if query else "")
        request = urllib.request.Request(url, headers={
            "x-apisports-key": self.api_key,
            "Accept": "application/json",
            "User-Agent": "PredictiveWinning/1.0 (documented API client)",
        })
        with self.opener(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        errors = payload.get("errors")
        if errors:
            raise APIFootballError(f"API-Football {path} returned errors: {str(errors)[:400]}")
        if not isinstance(payload.get("response"), list):
            raise APIFootballError(f"API-Football {path} returned an invalid response envelope.")
        return payload

    def resolve_competition(self, item, season=SEASON):
        payload = self.get("leagues", {
            "name": item["name"], "country": item["country"], "season": season,
        })
        matches = []
        for row in payload["response"]:
            league = row.get("league") or {}
            country = row.get("country") or {}
            if (str(league.get("name", "")).casefold() == item["name"].casefold()
                    and str(country.get("name", "")).casefold() == item["country"].casefold()):
                season_row = next((s for s in row.get("seasons", [])
                                   if int(s.get("year", -1)) == int(season)), None)
                if season_row:
                    matches.append((league, season_row))
        if len(matches) != 1:
            return {
                "competition": item["key"], "name": item["name"], "country": item["country"],
                "season": season, "status": "not_resolved" if not matches else "ambiguous",
                "odds_coverage": False, "reason": "No unique league-season match in provider catalogue.",
            }
        league, season_row = matches[0]
        covered = bool((season_row.get("coverage") or {}).get("odds"))
        return {
            "competition": item["key"], "name": item["name"], "country": item["country"],
            "season": season, "league_id": league.get("id"),
            "status": "odds_covered" if covered else "odds_not_covered",
            "odds_coverage": covered,
            "reason": None if covered else "Provider reports coverage.odds=false for this league-season.",
        }

    @staticmethod
    def _first_half_line(name):
        text = str(name or "").casefold()
        if not any(token in text for token in ("1st half", "first half", "half time", "halftime")):
            return None
        if not any(token in text for token in ("over", "under", "total", "goal")):
            return None
        match = re.search(r"(?:over|under)\s*(\d+(?:\.\d+)?)", text)
        return float(match.group(1)) if match else None

    def normalize_odds_response(self, payload, competition, fixture_index=None):
        fixtures = {}
        fixture_index = fixture_index or {}
        for item in payload.get("response", []):
            fixture = item.get("fixture") or {}
            fixture_id = fixture.get("id")
            fixture_meta = fixture_index.get(str(fixture_id), {})
            fixture_meta_core = fixture_meta.get("fixture") or {}
            league = item.get("league") or fixture_meta.get("league") or {}
            teams = item.get("teams") or fixture_meta.get("teams") or {}
            kickoff = fixture.get("date") or fixture_meta_core.get("date")
            if not fixture_id or not kickoff:
                continue
            try:
                kickoff_dt = datetime.fromisoformat(str(kickoff).replace("Z", "+00:00"))
            except ValueError:
                continue
            if kickoff_dt.tzinfo is None or kickoff_dt <= datetime.now(timezone.utc):
                continue
            status = (fixture.get("status") or fixture_meta_core.get("status") or {}).get("short")
            if status not in (None, "", "NS", "TBD"):
                continue
            key = str(fixture_id)
            row = fixtures.setdefault(key, {
                "id": f"api-football:{fixture_id}", "event_id": f"api-football:{fixture_id}",
                "provider_fixture_id": fixture_id,
                "home": (teams.get("home") or {}).get("name", ""),
                "away": (teams.get("away") or {}).get("name", ""),
                "kickoff": kickoff_dt.isoformat(), "status": "upcoming",
                "competition": competition["competition"], "league": league.get("name"),
                "country": competition["country"], "markets": [],
                "source_provider": "api-football", "booking_compatible": False,
            })
            for bookmaker in item.get("bookmakers") or []:
                for bet in bookmaker.get("bets") or []:
                    bet_name = bet.get("name", "")
                    for value in bet.get("values") or []:
                        line = self._first_half_line(f"{bet_name} {value.get('value') or ''}")
                        if line not in (0.5, 1.5):
                            continue
                        label = str(value.get("value") or "")
                        side = "Over" if re.search(r"over", label, re.I) else "Under" if re.search(r"under", label, re.I) else None
                        if side is None:
                            continue
                        try:
                            price = float(value.get("odd"))
                        except (TypeError, ValueError):
                            continue
                        if not 1 < price < 100:
                            continue
                        updated = item.get("update")
                        row["markets"].append({
                            "market_type": "first_half_total_goals",
                            "selection": side, "line": line, "odds": price,
                            "market_id": str(bet.get("id") or ""),
                            "outcome_id": label,
                            "specifier": f"total={line}",
                            "source_provider": "api-football",
                            "source_bookmaker_id": bookmaker.get("id"),
                            "source_bookmaker": bookmaker.get("name"),
                            "odds_last_update": updated,
                            "booking_compatible": False,
                        })
        return list(fixtures.values())

    def fetch_all(self, season=SEASON, max_pages_per_league=20):
        coverage, fixtures = [], []
        for item in COMPETITIONS:
            status = self.resolve_competition(item, season)
            coverage.append(status)
            if not status.get("odds_coverage"):
                continue
            today = datetime.now(timezone.utc).date()
            fixtures_payload = self.get("fixtures", {
                "league": status["league_id"], "season": season,
                "from": today.isoformat(),
                "to": (today + timedelta(days=14)).isoformat(),
                "timezone": "UTC",
            })
            fixture_index = {
                str(row.get("fixture", {}).get("id")): row
                for row in fixtures_payload.get("response", [])
                if row.get("fixture", {}).get("id") is not None
            }
            page_limit = max(1, min(int(max_pages_per_league), 20))
            pages_fetched = 0
            total_pages = 1
            for page in range(1, page_limit + 1):
                payload = self.get("odds", {
                    "league": status["league_id"], "season": season, "page": page,
                })
                fixtures.extend(self.normalize_odds_response(payload, status, fixture_index))
                pages_fetched += 1
                paging = payload.get("paging") or {}
                total_pages = int(paging.get("total", page))
                if int(paging.get("current", page)) >= total_pages:
                    break
            status["odds_pages_fetched"] = pages_fetched
            status["odds_pages_available"] = total_pages
            status["odds_pagination_may_be_truncated"] = pages_fetched < total_pages
        return {
            "source": "API-Football documented pre-match odds API",
            "source_url": "https://www.api-football.com/documentation-v3",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "season": season, "coverage": coverage, "fixtures": fixtures,
            "fixture_count": len(fixtures),
            "booking_compatible": False,
            "betting_use_authorized": False,
            "terms_review_required": True,
            "wager_placed": False,
            "limitations": [
                "Provider coverage is checked per league-season and does not guarantee every fixture or market.",
                "Odds are independent bookmaker quotes, not SportyBet prices or SportyBet event/market/outcome IDs.",
                "API-Football terms state that betting-platform use may require additional rights; confirm before enabling this feed for wagering.",
                "Only first-half total-goals lines 0.5 and 1.5 are normalized for the current independently validated markets.",
            ],
        }
