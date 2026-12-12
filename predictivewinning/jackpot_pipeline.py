"""Offline end-to-end Jackpot 12 scanner using verified fixture and SportyBet snapshots."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from predictivewinning.jackpot_1x2 import predict_1x2
from predictivewinning.jackpot_approval import (
    evaluate_1x2_selection, normalize_sportybet_1x2_market,
)

MAX_FIXTURE_FEED_AGE = timedelta(hours=24)
MAX_PROVIDER_PRICE_AGE = timedelta(minutes=15)
EVENT_MATCH_TOLERANCE_SECONDS = 60


def _aware(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is missing.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{label} must include a timezone offset.")
    return parsed.astimezone(timezone.utc)


def _same(left, right):
    return str(left or "").strip().casefold() == str(right or "").strip().casefold()


def _match_provider_event(fixture, provider_events, competition_aliases):
    fixture_kickoff = _aware(fixture.get("kickoff"), "Discovered kickoff")
    matches = []
    for event in provider_events:
        alias_key = f"{str(event.get('country') or '').strip()}|{str(event.get('league') or '').strip()}".casefold()
        canonical_competition = competition_aliases.get(alias_key)
        if not canonical_competition or not _same(canonical_competition, fixture.get("league")):
            continue
        if not _same(fixture.get("home"), event.get("home")):
            continue
        if not _same(fixture.get("away"), event.get("away")):
            continue
        if fixture.get("country") and event.get("country") and not _same(fixture["country"], event["country"]):
            continue
        try:
            provider_kickoff = _aware(event.get("kickoff"), "Provider kickoff")
        except ValueError:
            continue
        if abs((fixture_kickoff - provider_kickoff).total_seconds()) <= EVENT_MATCH_TOLERANCE_SECONDS:
            matches.append(event)
    return matches


def scan_jackpot_1x2(*, fixture_feed: dict, model_artifact: dict,
                     sportybet_snapshot: dict, sportybet_competition_aliases: dict | None = None,
                     team_aliases: dict | None = None,
                     now: datetime | None = None) -> dict:
    """Return only fully approved modal 1X2 selections; never create a wager."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware.")
    now = now.astimezone(timezone.utc)
    blockers = []
    approved, blocked = [], []

    try:
        fixture_captured = _aware(fixture_feed.get("captured_at"), "Fixture feed capture timestamp")
        fixture_age = now - fixture_captured
        if fixture_age < timedelta(seconds=0) or fixture_age > MAX_FIXTURE_FEED_AGE:
            blockers.append("Worldwide fixture discovery feed is stale or future-dated.")
    except ValueError as exc:
        fixture_age = None
        blockers.append(str(exc))

    try:
        price_captured = _aware(sportybet_snapshot.get("captured_at"), "SportyBet snapshot capture timestamp")
        price_age = now - price_captured
        if price_age < timedelta(seconds=0) or price_age > MAX_PROVIDER_PRICE_AGE:
            blockers.append("SportyBet snapshot is not current; required age is 0–15 minutes.")
    except ValueError as exc:
        price_captured, price_age = None, None
        blockers.append(str(exc))

    if not str(sportybet_snapshot.get("source") or "").lower().startswith("sportybet"):
        blockers.append("Provider snapshot is not identified as SportyBet.")
    if blockers:
        return {
            "status": "blocked", "generated_at": now.isoformat(),
            "fixture_count": len(fixture_feed.get("fixtures", [])),
            "provider_event_count": len(sportybet_snapshot.get("fixtures", [])),
            "approved_count": 0, "approved_selections": [],
            "jackpot_12_ready": False, "jackpot_12_line": [],
            "blockers": blockers, "blocked_candidates": [],
            "fixture_feed_age_seconds": fixture_age.total_seconds() if fixture_age is not None else None,
            "provider_price_age_seconds": price_age.total_seconds() if price_age is not None else None,
            "wager_placed": False, "booking_code_created": False,
        }

    provider_events = sportybet_snapshot.get("fixtures", [])
    competition_aliases = {
        str(key).strip().casefold(): str(value).strip()
        for key, value in (sportybet_competition_aliases or {}).items()
    }
    for fixture in fixture_feed.get("fixtures", []):
        fixture_id = str(fixture.get("event_id") or "").strip()
        if not fixture_id or str(fixture.get("status") or "").upper() not in ("STATUS_SCHEDULED", "SCHEDULED"):
            blocked.append({"fixture_event_id": fixture_id or None, "reason": "Fixture is missing an event ID or is not scheduled."})
            continue
        matches = _match_provider_event(fixture, provider_events, competition_aliases)
        if len(matches) != 1:
            blocked.append({"fixture_event_id": fixture_id,
                            "reason": "Provider event reconciliation is ambiguous or unmatched; an exact country/league alias, teams and kickoff are required.",
                            "provider_matches": len(matches)})
            continue
        provider_event = matches[0]
        if not provider_event.get("event_id"):
            blocked.append({"fixture_event_id": fixture_id, "reason": "Matched provider event has no exact provider event ID."})
            continue
        raw_markets = [m for m in provider_event.get("markets", [])
                       if str(m.get("market_id") or "") == "1"]
        if len(raw_markets) != 1:
            blocked.append({"fixture_event_id": fixture_id,
                            "provider_event_id": provider_event["event_id"],
                            "reason": "Exactly one SportyBet full-time 1X2 market ID 1 is required.",
                            "market_id_1_count": len(raw_markets)})
            continue
        market = normalize_sportybet_1x2_market(
            raw_markets[0], event_id=provider_event["event_id"],
            captured_at=sportybet_snapshot["captured_at"], source="SportyBet",
        )
        if market is None:
            blocked.append({"fixture_event_id": fixture_id,
                            "provider_event_id": provider_event["event_id"],
                            "reason": "SportyBet market ID 1 failed exact 1X2 market/outcome taxonomy validation."})
            continue

        prediction = predict_1x2(
            model_artifact, str(fixture.get("league") or ""),
            str(fixture.get("home") or ""), str(fixture.get("away") or ""),
            team_aliases=team_aliases or {},
        )
        if prediction.get("eligible") is not True:
            blocked.append({"fixture_event_id": fixture_id,
                            "provider_event_id": provider_event["event_id"],
                            "reason": prediction.get("reason", "No validated competition-specific 1X2 model.")})
            continue
        provider_normalized = {
            "event_id": str(provider_event["event_id"]),
            "competition": str(fixture["league"]),
            "home": str(provider_event["home"]),
            "away": str(provider_event["away"]),
            "kickoff": str(provider_event["kickoff"]),
            "status": "OPEN" if str(provider_event.get("status") or "").casefold()
                      in ("not start", "not_started", "scheduled", "pre", "open") else str(provider_event.get("status") or ""),
            "source": "SportyBet",
        }
        validation = prediction.get("validation") or {}
        if not isinstance(validation, dict) or validation.get("eligible") is not True:
            blocked.append({"fixture_event_id": fixture_id,
                            "provider_event_id": provider_event["event_id"],
                            "reason": "Model artifact validation record is not explicitly eligible."})
            continue
        outcome_results = []
        for outcome in market["outcomes"]:
            result = evaluate_1x2_selection(
                discovered_fixture=fixture, provider_event=provider_normalized,
                market=market, outcome_id=outcome["outcome_id"],
                independent_probabilities=prediction["calibrated_probabilities"],
                model_validation=validation, now=now,
            )
            if result["approved"]:
                result["competition"] = fixture.get("league")
                result["provider_competition_label"] = provider_event.get("league")
                result["provider_country"] = provider_event.get("country")
                result["home_team"] = fixture.get("home")
                result["away_team"] = fixture.get("away")
                result["kickoff"] = fixture.get("kickoff")
                result["home_team_model_key"] = prediction.get("home_team_model_key")
                result["away_team_model_key"] = prediction.get("away_team_model_key")
                result["model_version"] = prediction.get("model_version")
                result["latest_label_date"] = prediction.get("latest_label_date")
                approved.append(result)
            else:
                outcome_results.append(result)
        if not any(r.get("fixture_event_id") == fixture_id for r in approved):
            blocked.append({
                "fixture_event_id": fixture_id, "provider_event_id": provider_event["event_id"],
                "reason": "No modal 1X2 outcome passed the odds, freshness and positive-EV gates.",
                "outcome_blockers": [item["blockers"] for item in outcome_results],
            })

    approved.sort(key=lambda item: (-item["independent_probability"],
                                    -item["expected_value_per_unit_stake"]))
    ready = len(approved) >= 12
    return {
        "status": "approved_selections_available" if approved else "no_approved_selections",
        "generated_at": now.isoformat(),
        "fixture_count": len(fixture_feed.get("fixtures", [])),
        "provider_event_count": len(provider_events),
        "approved_count": len(approved),
        "approved_selections": approved,
        "jackpot_12_ready": ready,
        "jackpot_12_line": approved[:12] if ready else [],
        "blocked_candidates": blocked,
        "fixture_feed_age_seconds": fixture_age.total_seconds() if fixture_age is not None else None,
        "provider_price_age_seconds": price_age.total_seconds() if price_age is not None else None,
        "odds_range": [2.0, 4.0],
        "max_price_age_minutes": 15,
        "wager_placed": False,
        "booking_code_created": False,
    }
