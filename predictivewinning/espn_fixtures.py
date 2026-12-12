"""Public ESPN soccer scoreboard adapter and competition mapping.

ESPN's public site scoreboard is used for fixtures only. It supplies no
bookmaker market IDs or odds, and is not represented as an official developer API.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
ESPN_LEAGUES_URL = "https://sports.core.api.espn.com/v2/sports/soccer/leagues?limit=1000"

# Canonical competition IDs are only assigned where the historical corpus has
# an explicit reviewed mapping. Other discovered ESPN leagues remain research-only.
LEAGUES = {
    "eng.1": ("ENG_1_premier-league", "England"),
    "eng.2": ("ENG_2_championship", "England"),
    "eng.3": ("ENG_3_league-one", "England"),
    "eng.4": ("ENG_4_league-two", "England"),
    "eng.5": ("ENG_5_national-league", "England"),
    "eng.w.1": ("ESPN_eng_w_1", "England"),
    "esp.1": ("ESP_1_la-liga", "Spain"),
    "esp.2": ("ESP_2_segunda-division", "Spain"),
    "esp.w.1": ("ESPN_esp_w_1", "Spain"),
    "ita.1": ("ITA_1_serie-a", "Italy"),
    "ita.2": ("ITA_2_serie-b", "Italy"),
    "ger.1": ("GER_1_bundesliga", "Germany"),
    "ger.2": ("GER_2_2-bundesliga", "Germany"),
    "fra.1": ("FRA_1_ligue-1", "France"),
    "fra.2": ("FRA_2_ligue-2", "France"),
    "sco.1": ("SCO_1_premiership", "Scotland"),
    "uefa.champions": ("UEFA_1_champions-league", "Europe"),
    "uefa.europa": ("UEFA_1_europa-league", "Europe"),
    "uefa.europa.conf": ("UEFA_1_conference-league", "Europe"),
    "uefa.wchampions": ("ESPN_uefa_wchampions", "Europe"),
    "aut.1": ("AUT_1_bundesliga", "Austria"),
    "bra.1": ("BRA_1_serie-a", "Brazil"),
    "ned.1": ("NED_1_eredivisie", "Netherlands"),
    "por.1": ("POR_1_primeira-liga", "Portugal"),
    "rsa.1": ("RSA_1_premier-league", "South Africa"),
    "usa.1": ("USA_1_mls", "United States"),
    "usa.nwsl": ("ESPN_usa_nwsl", "United States"),
    "mex.1": ("MEX_1_liga-mx", "Mexico"),
    "arg.1": ("ARG_1_primera-division", "Argentina"),
    "col.1": ("COL_1_primera-a", "Colombia"),
    "ksa.1": ("SAU_1_pro-league", "Saudi Arabia"),
    "tur.1": ("TUR_1_super-lig", "Turkey"),
    "bel.1": ("BEL_1_first-division-a", "Belgium"),
    "gre.1": ("GRE_1_super-league", "Greece"),
    "jpn.1": ("JPN_1_j1-league", "Japan"),
    "chn.1": ("CHN_1_super-league", "China"),
    "ind.1": ("IND_1_super-league", "India"),
    "aus.1": ("AUS_1_a-league", "Australia"),
    "nga.1": ("NGA_1_premier-football-league", "Nigeria"),
    "gha.1": ("GHA_1_premier-league", "Ghana"),
    "fifa.world": ("ESPN_fifa_world", "International"),
    "fifa.wwc": ("ESPN_fifa_wwc", "International"),
    "caf.nations": ("ESPN_caf_nations", "Africa"),
    "caf.champions": ("ESPN_caf_champions", "Africa"),
    "afc.champions": ("ESPN_afc_champions", "Asia"),
    "eng.league_cup": ("ESPN_eng_league_cup", "England"),
    "eng.fa": ("ESPN_eng_fa", "England"),
    "esp.copa_del_rey": ("ESPN_esp_copa_del_rey", "Spain"),
    "ger.dfb_pokal": ("ESPN_ger_dfb_pokal", "Germany"),
    "ita.coppa_italia": ("ESPN_ita_coppa_italia", "Italy"),
    "fra.coupe_de_france": ("ESPN_fra_coupe_de_france", "France"),
    "conmebol.libertadores": ("ESPN_conmebol_libertadores", "South America"),
    "concacaf.champions": ("ESPN_concacaf_champions", "North/Central America"),
    "uefa.nations": ("ESPN_uefa_nations", "Europe"),
    "fifa.worldq.uefa": ("ESPN_fifa_worldq_uefa", "Europe"),
    "fifa.worldq.concacaf": ("ESPN_fifa_worldq_concacaf", "North/Central America"),
    "fifa.worldq.conmebol": ("ESPN_fifa_worldq_conmebol", "South America"),
    "fifa.worldq.afc": ("ESPN_fifa_worldq_afc", "Asia"),
    "fifa.worldq.caf": ("ESPN_fifa_worldq_caf", "Africa"),
}

COUNTRY_BY_PREFIX = {
    "eng": "England", "esp": "Spain", "ita": "Italy", "ger": "Germany",
    "fra": "France", "sco": "Scotland", "ned": "Netherlands", "por": "Portugal",
    "aut": "Austria", "bel": "Belgium", "tur": "Turkey", "gre": "Greece",
    "swe": "Sweden", "den": "Denmark", "nor": "Norway", "rus": "Russia",
    "bra": "Brazil", "arg": "Argentina", "col": "Colombia", "chi": "Chile",
    "uru": "Uruguay", "per": "Peru", "par": "Paraguay", "ecu": "Ecuador",
    "ven": "Venezuela", "bol": "Bolivia", "mex": "Mexico", "usa": "United States",
    "crc": "Costa Rica", "hon": "Honduras", "gua": "Guatemala", "slv": "El Salvador",
    "rsa": "South Africa", "nga": "Nigeria", "gha": "Ghana", "ksa": "Saudi Arabia",
    "jpn": "Japan", "chn": "China", "ind": "India", "aus": "Australia",
    "uefa": "Europe", "caf": "Africa", "afc": "Asia", "fifa": "International",
    "concacaf": "North/Central America", "conmebol": "South America",
    "global": "International", "nonfifa": "International",
}


class FixtureFeedError(RuntimeError):
    pass


def _event_to_fixture(event: dict, league_slug: str, competition: str, country: str):
    competitions = event.get("competitions") or []
    comp = competitions[0] if competitions else {}
    competitors = comp.get("competitors") or []
    home = next((x for x in competitors if x.get("homeAway") == "home"), None)
    away = next((x for x in competitors if x.get("homeAway") == "away"), None)
    if not home or not away:
        return None
    home_team = home.get("team") or {}
    away_team = away.get("team") or {}
    kickoff = comp.get("startDate") or event.get("date")
    if not kickoff:
        return None
    try:
        start = datetime.fromisoformat(str(kickoff).replace("Z", "+00:00"))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    status = (comp.get("status") or {}).get("type") or {}
    if status.get("completed") or status.get("state") in ("in", "post"):
        return None
    return {
        "event_id": str(event.get("id") or ""),
        "home": str(home_team.get("displayName") or home_team.get("name") or ""),
        "away": str(away_team.get("displayName") or away_team.get("name") or ""),
        "kickoff": start.astimezone(timezone.utc).isoformat(),
        "kickoff_ms": int(start.timestamp() * 1000),
        "league": competition,
        "country": country,
        "source_competition": league_slug,
        "status": str(status.get("name") or "STATUS_SCHEDULED"),
        "markets": [],
        "source": "ESPN public scoreboard",
        "market_data_available": False,
    }


class ESPNFixtureClient:
    def __init__(self, timeout: float = 12.0, base_url: str = ESPN_BASE,
                 leagues_url: str = ESPN_LEAGUES_URL, max_workers: int = 8):
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")
        self.leagues_url = leagues_url
        self.max_workers = max(1, min(int(max_workers), 16))

    def _discover_league_slugs(self) -> list[str]:
        request = urllib.request.Request(self.leagues_url, headers={
            "Accept": "application/json",
            "User-Agent": "PredictiveWinning-fixture-reader/1.0",
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise FixtureFeedError(f"ESPN soccer league catalogue unavailable: {exc}") from exc
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise FixtureFeedError("ESPN soccer league catalogue returned an invalid structure.")
        slugs = []
        for item in items:
            ref = str((item or {}).get("$ref") or "")
            path = urllib.parse.urlparse(ref).path
            if "/leagues/" not in path:
                continue
            slug = path.rsplit("/leagues/", 1)[-1].strip("/")
            if slug and slug not in slugs:
                slugs.append(slug)
        if not slugs:
            raise FixtureFeedError("ESPN soccer league catalogue contained no usable league slugs.")
        return slugs

    def _league_identity(self, slug: str) -> tuple[str, str]:
        if slug in LEAGUES:
            return LEAGUES[slug]
        prefix = slug.split(".", 1)[0].casefold()
        country = COUNTRY_BY_PREFIX.get(prefix, "International / Unclassified")
        return "ESPN_" + slug.upper().replace(".", "_"), country

    def _get(self, league_slug: str, dates: str) -> dict:
        query = urllib.parse.urlencode({"dates": dates, "limit": 500})
        url = f"{self.base_url}/{urllib.parse.quote(league_slug, safe='.')}/scoreboard?{query}"
        request = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": "PredictiveWinning-fixture-reader/1.0",
        })
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise FixtureFeedError(f"ESPN HTTP {exc.code} for {league_slug}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise FixtureFeedError(f"ESPN fixture request failed for {league_slug}: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("events", []), list):
            raise FixtureFeedError(f"ESPN returned an invalid scoreboard for {league_slug}.")
        return payload

    def _collect_league(self, slug: str, date_range: str, start, days: int, now: datetime):
        competition, country = self._league_identity(slug)
        league_rows, league_errors, payloads = [], [], []
        try:
            try:
                payloads = [self._get(slug, date_range)]
            except FixtureFeedError as range_error:
                if "HTTP 400" not in str(range_error) or slug not in LEAGUES:
                    raise
                for offset in range(days + 1):
                    day = start + timedelta(days=offset)
                    try:
                        payloads.append(self._get(slug, day.strftime("%Y%m%d")))
                    except FixtureFeedError as day_error:
                        league_errors.append({"competition": slug, "date": day.isoformat(),
                                              "message": str(day_error)})
            for payload in payloads:
                for event in payload.get("events", []):
                    fixture = _event_to_fixture(event, slug, competition, country)
                    if fixture and fixture["kickoff_ms"] > int(now.timestamp() * 1000):
                        league_rows.append(fixture)
        except FixtureFeedError as exc:
            league_errors.append({"competition": slug, "message": str(exc)})
        coverage = {"league_slug": slug, "competition": competition,
                    "country": country, "fixture_count": len(league_rows),
                    "status": "captured" if league_rows else ("error" if league_errors else "no_upcoming_fixtures"),
                    "errors": league_errors}
        return league_rows, league_errors, coverage

    def get_fixtures(self, days: int = 14, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        days = max(1, min(int(days), 30))
        start = now.astimezone(timezone.utc).date()
        end = (now + timedelta(days=days)).astimezone(timezone.utc).date()
        date_range = f"{start:%Y%m%d}-{end:%Y%m%d}"
        fixtures, errors, coverage = [], [], []
        catalog_source = "ESPN soccer leagues catalogue"
        try:
            slugs = self._discover_league_slugs()
        except FixtureFeedError as exc:
            slugs = list(LEAGUES)
            catalog_source = "curated fallback list"
            errors.append({"competition": "league_catalogue", "message": str(exc)})
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            results = list(pool.map(
                lambda slug: self._collect_league(slug, date_range, start, days, now), slugs
            ))
        for league_rows, league_errors, league_coverage in results:
            fixtures.extend(league_rows)
            errors.extend(league_errors)
            coverage.append(league_coverage)
        unique = {item["event_id"]: item for item in fixtures if item["event_id"]}
        ordered = sorted(unique.values(), key=lambda item: item["kickoff_ms"])
        if not ordered and errors:
            raise FixtureFeedError("No upcoming fixtures were retrieved; " + "; ".join(x["message"] for x in errors[:3]))
        return {
            "source": "ESPN public soccer scoreboard (fixture data only)",
            "source_url": "https://site.api.espn.com/apis/site/v2/sports/soccer",
            "league_catalogue_url": self.leagues_url,
            "league_catalogue_source": catalog_source,
            "league_count": len(slugs),
            "league_coverage": coverage,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "timezone": "UTC",
            "fixture_count": len(ordered),
            "fixtures": ordered,
            "market_data_available": False,
            "fixture_errors": errors,
            "booking_code": None,
        }

def predict_fixture_markets(snapshot: dict, model) -> list[dict]:
    """Produce transparent event-model estimates; never invent odds or booking IDs."""
    rows = []
    for fixture in snapshot.get("fixtures", []):
        try:
            estimate = model.predict(
                fixture.get("league", ""), fixture.get("home", ""),
                fixture.get("away", ""), country=fixture.get("country"),
            )
        except (ValueError, KeyError):
            continue
        base = {
            "event_id": fixture.get("event_id"),
            "home_team": fixture.get("home"),
            "away_team": fixture.get("away"),
            "competition": fixture.get("league"),
            "kickoff": fixture.get("kickoff"),
            "source": snapshot.get("source"),
            "odds": None,
            "market_id": None,
            "outcome_id": None,
            "is_bet": False,
            "team_sample": estimate.get("team_sample"),
        }
        for key, probability in estimate.items():
            if key.endswith("_over_7_5") or key.endswith("_over_8_5") or key.endswith("_over_9_5") or key.endswith("_over_10_5") or key.endswith("_over_2_5") or key.endswith("_over_3_5") or key.endswith("_over_4_5") or key.endswith("_over_5_5") or key.endswith("_over_0_5") or key.endswith("_over_1_5"):
                if not isinstance(probability, (int, float)):
                    continue
                gate = (estimate.get("market_gates") or {}).get(key)
                feature, line = key.rsplit("_over_", 1)
                label = {"corners": "Corners", "cards": "Cards", "first_half_goals": "First-half goals"}.get(feature, feature.replace("_", " ").title())
                rows.append({
                    **base, "model_market_key": key, "market_name": f"{label} over {line.replace('_', '.')}",
                    "selection": f"Over {line.replace('_', '.')}",
                    "model_probability": round(float(probability), 6),
                    "model_validation": gate if isinstance(gate, dict) else None,
                    "validation_status": "validation_passed" if isinstance(gate, dict) and gate.get("passed") is True else "validation_pending",
                    "blocked_reason": None if isinstance(gate, dict) and gate.get("passed") is True else "Research estimate only: this market has not passed its deployment validation gate.",
                })
        if "first5_goal_research_estimate" in estimate:
            gate = (estimate.get("market_gates") or {}).get("first5_goal")
            probability = float(estimate["first5_goal_research_estimate"])
            rows.append({
                **base, "model_market_key": "first5_goal", "market_name": "Goal in first five minutes",
                "selection": "Yes", "model_probability": round(probability, 6),
                "model_validation": {"passed": gate is True, "reasons": [] if gate is True else ["First-five deployment gate has not passed."]},
                "validation_status": "validation_passed" if gate is True else "validation_pending",
                "blocked_reason": None if gate is True else "Research estimate only: first-five deployment gate has not passed.",
            })
    return rows
