"""SportyBet Nigeria public-web API adapter.

SportyBet has no supported third-party developer API. These undocumented
public-web routes may change or be unavailable. No stealth, login, CAPTCHA
bypass, proxy rotation, or anti-bot evasion is used.

The only write route is /orders/share: a non-staking betslip reservation.
That POST is single-attempt and is never retried.
"""
from __future__ import annotations
import json, math, os, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

BASE_URL = os.getenv("SPORTYBET_API_BASE_URL", "https://www.sportybet.com").rstrip("/")
REGION = os.getenv("SPORTYBET_REGION", "ng").lower()
TIMEOUT = float(os.getenv("SPORTYBET_TIMEOUT_SECONDS", "15"))
# Enables only a non-staking share-code reservation after every live/model gate.
# SportyBet's actual Place Bet / stake submission is deliberately not implemented.
SHARE_CODE_ENABLED = os.getenv("SPORTYBET_SHARE_CODE_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
MIN_INTERVAL = float(os.getenv("SPORTYBET_MIN_INTERVAL_SECONDS", "0.5"))
SPORT_ID = "sr:sport:1"
NON_RESULT_MARKET_IDS = ["18","23","24","26","27","28","29","30","31","32","33","34","36","45","55","56","57","58","59","68","71","74","75","76","77","90","93","95","98","166","172"]
RESULT_MARKET_IDS = {"1","10","11","12","13","14","15","16","35","37","60","63","64","65","78","83","85","86","87"}

class SportyBetError(RuntimeError):
    def __init__(self, code, message, status=None, upstream_code=None,
                 upstream_message=None, request_path=None):
        super().__init__(message)
        self.code, self.status = code, status
        self.upstream_code = None if upstream_code is None else str(upstream_code)
        self.upstream_message = upstream_message
        self.request_path = request_path

class SportyBetClient:
    def __init__(self, base_url=BASE_URL, region=REGION):
        self.api = f"{base_url.rstrip('/')}/api/{region.lower()}"
        self.region = region.upper()
        self.last_request = 0.0
        self.cooldown_until = 0.0

    @staticmethod
    def _retry_after_seconds(value):
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                parsed = parsedate_to_datetime(str(value))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None

    def _request(self, path, method="GET", payload=None, retries=2):
        now = time.monotonic()
        if now < self.cooldown_until:
            remaining = int(self.cooldown_until - now + 0.999)
            raise SportyBetError("RATE_LIMITED",
                f"SportyBet cooldown active; refusing another request for {remaining}s.",
                status=429, request_path=path.split("?", 1)[0])
        delay = MIN_INTERVAL - (now - self.last_request)
        if delay > 0: time.sleep(delay)
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(self.api + path, data=data, method=method, headers={
            "Accept":"application/json", "Content-Type":"application/json",
            "Current-Country":self.region,
            "User-Agent":"PredictiveWinning/1.0 (public-data client)"
        })
        attempts = retries + 1 if method == "GET" else 1
        for attempt in range(attempts):
            self.last_request = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
                    raw = response.read()
                result = json.loads(raw.decode("utf-8"))
                if not isinstance(result, dict):
                    raise SportyBetError("MALFORMED_RESPONSE", "Upstream response was not a JSON object.")
                biz = result.get("bizCode")
                if biz is not None and str(biz) != "10000":
                    # Preserve the provider's diagnostic envelope. Do not retry
                    # or mutate parameters to evade an explicit business rejection.
                    upstream_message = next((result.get(key) for key in
                        ("bizMsg", "bizMessage", "message", "msg")
                        if isinstance(result.get(key), str) and result.get(key).strip()), None)
                    detail = f"SportyBet rejected {path} (bizCode={biz})"
                    if upstream_message:
                        detail += f": {upstream_message[:240]}"
                    if str(biz) == "19411":
                        # SportyBet's explicit rate-limit business code. Stop this
                        # client instance from immediately re-requesting the feed.
                        self.cooldown_until = time.monotonic() + 900
                        raise SportyBetError("UPSTREAM_REJECTED", detail,
                            upstream_code=biz, upstream_message=upstream_message,
                            request_path=path.split("?", 1)[0])
                    raise SportyBetError("UPSTREAM_REJECTED", detail,
                        upstream_code=biz, upstream_message=upstream_message,
                        request_path=path.split("?", 1)[0])
                return result
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    retry_after = self._retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
                    # Never retry a 429 in the same run. Honor Retry-After as a
                    # cooldown for later calls made by this client instance.
                    self.cooldown_until = time.monotonic() + (retry_after if retry_after is not None else 900)
                    wait = int(self.cooldown_until - time.monotonic() + 0.999)
                    raise SportyBetError("RATE_LIMITED",
                        f"SportyBet returned HTTP 429; automatic retries stopped. Cooldown: {wait}s.",
                        exc.code, request_path=path.split("?", 1)[0]) from exc
                if method == "GET" and attempt + 1 < attempts and exc.code >= 500:
                    time.sleep(min(2 ** attempt, 4)); continue
                code = "FORBIDDEN" if exc.code == 403 else "HTTP_ERROR"
                raise SportyBetError(code, f"SportyBet returned HTTP {exc.code}.", exc.code) from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if method == "GET" and attempt + 1 < attempts:
                    time.sleep(min(2 ** attempt, 4)); continue
                raise SportyBetError("NETWORK_OR_PARSE_ERROR", str(exc)) from exc
        raise SportyBetError("NETWORK_ERROR", "SportyBet request failed.")

    def get_fixtures(self, timeline_hours=168, max_pages=100, market_ids=None, page_size=100):
        market_ids = market_ids or NON_RESULT_MARKET_IDS
        timeline_hours = max(12, min(int(timeline_hours), 168))
        fixtures, captured = [], datetime.now(timezone.utc).isoformat()
        page_size = max(20, min(int(page_size), 100))
        max_pages = max(1, min(int(max_pages), 100))
        seen_events = set()
        pages_fetched = 0
        for page in range(1, max_pages + 1):
            params = urllib.parse.urlencode({
                "sportId":SPORT_ID, "marketId":",".join(market_ids),
                "pageSize":page_size, "pageNum":page, "option":1,
                "timeline":timeline_hours
            })
            response = self._request("/factsCenter/pcUpcomingEvents?" + params)
            page_events = []
            for tournament in (response.get("data") or {}).get("tournaments") or []:
                for event in tournament.get("events") or []:
                    start = _int(event.get("estimateStartTime"))
                    markets = []
                    for market in event.get("markets") or []:
                        mid = str(market.get("id", ""))
                        if mid in RESULT_MARKET_IDS and mid not in market_ids: continue
                        outcomes = []
                        for outcome in market.get("outcomes") or []:
                            try: price = float(outcome.get("odds"))
                            except (TypeError, ValueError): continue
                            if price <= 1: continue
                            outcomes.append({"outcome_id":str(outcome.get("id","")),
                                "name":str(outcome.get("desc","")), "odds":price,
                                "active":outcome.get("isActive",1) in (1,True,"1")})
                        market_status = market.get("status")
                        market_active = market_status in ("OPEN", "ACTIVE", 1, True, "1")
                        markets.append({"market_id":mid,
                            "name":str(market.get("desc") or market.get("name") or mid),
                            "specifier":market.get("specifier"), "status":market_status,
                            "active":market_active, "outcomes":outcomes})
                    page_events.append({"sport_id":SPORT_ID, "event_id":str(event.get("eventId","")),
                        "home":str(event.get("homeTeamName","")), "away":str(event.get("awayTeamName","")),
                        "kickoff_ms":start,
                        "kickoff":datetime.fromtimestamp(start/1000,timezone.utc).isoformat() if start else None,
                        "status":str(event.get("matchStatus","")),
                        "league":str(tournament.get("name","")),
                        "country":str(tournament.get("categoryName","")), "markets":markets})
            pages_fetched += 1
            for fixture in page_events:
                event_id = fixture.get("event_id")
                if event_id and event_id not in seen_events:
                    seen_events.add(event_id)
                    fixtures.append(fixture)
            if len(page_events) < page_size:
                break
        return {"source":"SportyBet Nigeria public web feed (undocumented; unsupported)",
            "source_url":f"{BASE_URL}/ng/", "captured_at":captured, "timezone":"UTC",
            "fixtures":fixtures, "fixture_count":len(fixtures),
            "market_ids_requested":market_ids, "official_developer_api":False,
            "coverage_scope":"all football competitions returned by the provider's upcoming-events catalogue",
            "pages_fetched":pages_fetched, "page_size":page_size,
            "page_limit":max_pages, "pagination_may_be_truncated":pages_fetched >= max_pages and len(page_events) >= page_size}

    def create_share_code(self, selections):
        if not SHARE_CODE_ENABLED:
            raise SportyBetError("SHARE_CODE_DISABLED", "Non-staking share-code generation is disabled by configuration.")
        if not selections or len(selections) > 12:
            raise SportyBetError("INVALID_SELECTION_COUNT", "A share slip must contain 1–12 selections.")
        payload = {"selections":[{"eventId":s["event_id"],"marketId":s["market_id"],
            "specifier":s.get("specifier"),"outcomeId":s["outcome_id"]} for s in selections]}
        # Non-staking share reservation. Single attempt; never retry this POST.
        result = self._request("/orders/share", method="POST", payload=payload, retries=0)
        data = result.get("data") or {}
        code = str(data.get("shareCode") or "").strip().upper()
        if not code or not code.isalnum():
            raise SportyBetError("NO_SHARE_CODE", "SportyBet did not return a valid shareCode.")
        return {"booking_code":code,"share_url":data.get("shareURL"),
            "deadline_ms":_int(data.get("deadline")), "returned_outcomes":data.get("outcomes") or [],
            "unavailable_outcomes":data.get("unavailableOutcomes") or [],
            "status":"sportybet_share_code_created","share_code_generation_enabled":True,
            "automatic_staking_enabled":False,"stake_submitted":False,"wager_placed":False}

def _int(value):
    try: return int(value)
    except (TypeError, ValueError): return None

def validate_and_book(client, selections):
    """Re-fetch live data and validate exact IDs before creating the share code."""
    if not selections or len(selections) > 12:
        return {"status": "validation_failed_no_booking_created",
                "errors": ["A share slip must contain 1–12 selections."],
                "wager_placed": False, "booking_code": None}
    live = client.get_fixtures(timeline_hours=168, max_pages=100)
    now = int(time.time()*1000)
    by_id = {f["event_id"]:f for f in live["fixtures"]}
    errors, resolved, seen = [], [], set()
    for i, s in enumerate(selections, 1):
        if s.get("booking_compatible") is not True or str(s.get("source_provider") or "").strip().lower() != "sportybet":
            errors.append(f"Leg {i}: external odds-provider IDs cannot be used; exact SportyBet provider provenance is required.")
            continue
        event_id, market_id, specifier, outcome_id = (
            str(s.get(k) or "").strip() for k in ("event_id", "market_id", "specifier", "outcome_id")
        )
        key = (event_id, market_id, outcome_id, specifier)
        if not all((event_id, market_id, specifier, outcome_id)):
            errors.append(f"Leg {i}: exact event_id, market_id, specifier and outcome_id are required."); continue
        if key in seen:
            errors.append(f"Leg {i}: duplicate selection."); continue
        seen.add(key)
        fixture = by_id.get(event_id)
        requested_sport = str(s.get("sport_id") or "")
        if requested_sport != SPORT_ID:
            errors.append(f"Leg {i}: this adapter only supports the explicitly configured football sport ID; cross-sport booking is blocked.")
            continue
        if not fixture:
            errors.append(f"Leg {i}: event is not in the current upcoming feed."); continue
        if not fixture["kickoff_ms"] or fixture["kickoff_ms"] <= now:
            errors.append(f"Leg {i}: event has started or kickoff is unknown."); continue
        fixture_status = str(fixture.get("status", "")).strip().casefold()
        if fixture_status not in ("not start", "not_started", "not started", "0"):
            errors.append(f"Leg {i}: fixture is not confirmed upcoming."); continue
        markets = [m for m in fixture["markets"] if m["market_id"] == market_id and
                   m.get("specifier") == specifier]
        if not markets:
            errors.append(f"Leg {i}: exact market/specifier is no longer available."); continue
        market = markets[0]
        if market.get("status") not in (0, "0"):
            errors.append(f"Leg {i}: exact market is not confirmed active."); continue
        if market_id in RESULT_MARKET_IDS or any(x in market["name"].lower() for x in ("1x2","double chance","draw no bet")):
            errors.append(f"Leg {i}: H/D/A or result market is prohibited."); continue
        outcome = next((o for o in market["outcomes"] if o["outcome_id"] == outcome_id),None)
        if not outcome or not outcome["active"]:
            errors.append(f"Leg {i}: exact outcome is unavailable."); continue
        odds = outcome["odds"]
        if odds < 2.00 or odds > 4.00:
            errors.append(
                f"Leg {i}: live odds {odds:.2f} are outside the 2.00–4.00 booking range."
            ); continue
        try: probability = float(s["model_probability"])
        except (KeyError,TypeError,ValueError): probability = 0
        if not 0 < probability < 1:
            errors.append(f"Leg {i}: an independently modelled probability is required."); continue
        evidence = s.get("model_validation")
        if not isinstance(evidence, dict) or evidence.get("passed") is not True:
            errors.append(f"Leg {i}: no passed market-specific out-of-sample validation gate."); continue
        if evidence.get("sport_id") != requested_sport:
            errors.append(f"Leg {i}: independent model evidence is not explicitly validated for this exact sport.")
            continue
        try:
            test_n = int(evidence["test_matches"])
            calibration_n = int(evidence["calibration_matches"])
            brier, baseline_brier = float(evidence["brier"]), float(evidence["baseline_brier"])
            log_loss, baseline_log_loss = float(evidence["log_loss"]), float(evidence["baseline_log_loss"])
            ece, age = float(evidence["ece"]), int(evidence["data_age_days"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"Leg {i}: model validation evidence is incomplete."); continue
        metric_values = (brier, baseline_brier, log_loss, baseline_log_loss, ece)
        if (not all(math.isfinite(value) for value in metric_values)
                or not (0 <= brier <= 1 and 0 <= baseline_brier <= 1
                        and 0 <= ece <= 1 and log_loss >= 0 and baseline_log_loss >= 0)):
            errors.append(f"Leg {i}: model validation metrics are invalid."); continue
        if (not evidence.get("market_key") or evidence.get("market_key") != s.get("model_market_key")
                or test_n < 50 or calibration_n < 30 or brier >= baseline_brier
                or log_loss >= baseline_log_loss or ece > 0.05 or age < 0 or age > 365):
            errors.append(f"Leg {i}: model evidence does not meet sample, calibration, baseline and freshness gates."); continue
        if probability*odds-1 <= 0:
            errors.append(f"Leg {i}: no positive expected value at current live odds."); continue
        resolved.append({**s,"live_odds":odds,"event":f'{fixture["home"]} vs {fixture["away"]}',
            "market":market["name"],"outcome":outcome["name"],"kickoff":fixture["kickoff"]})
    if errors:
        return {"status":"validation_failed_no_booking_created","errors":errors,
            "wager_placed":False,"booking_code":None}
    result = client.create_share_code(resolved)
    returned = result.get("returned_outcomes",[])
    if result.get("unavailable_outcomes") or (returned and len(returned) != len(resolved)):
        result["status"] = "sportybet_created_code_but_selection_set_mismatch"
        result["warning"] = "SportyBet returned a different leg count or unavailable outcomes; inspect before use."
    result["legs_requested"] = [{k:s.get(k) for k in ("event","market","outcome","live_odds","model_probability","kickoff")} for s in resolved]
    combined = 1.0
    for s in resolved: combined *= s["live_odds"]
    result["combined_live_odds"] = round(combined,4)
    return result
