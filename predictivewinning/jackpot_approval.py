"""Fail-closed final gates for a single independent 1X2 selection.

This module accepts normalized source records. It does not fetch SportyBet,
create slips, place bets, or trust bookmaker-implied probabilities as model inputs.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

OUTCOMES = ("home", "draw", "away")
SPORTYBET_1X2_MARKET_ID = "1"
SPORTYBET_1X2_OUTCOME_IDS = {"1": "home", "2": "draw", "3": "away"}
SPORTYBET_1X2_MARKET_NAMES = {"1x2", "match result", "full time result", "full-time result", "match result 1x2"}
MIN_ODDS = 2.00
MAX_ODDS = 4.00
MAX_PRICE_AGE = timedelta(minutes=15)
MAX_EVENT_KICKOFF_DIFFERENCE_SECONDS = 60



def normalize_sportybet_1x2_market(raw_market: dict, *, event_id: str,
                                    captured_at: str, source: str = "SportyBet") -> dict | None:
    """Normalize only the cross-checked full-time 1X2 market ID/outcome-ID tuple."""
    if not isinstance(raw_market, dict):
        return None
    market_id = str(raw_market.get("market_id") or "").strip()
    market_name = re.sub(r"\\s+", " ", str(raw_market.get("name") or "").strip().casefold())
    if market_id != SPORTYBET_1X2_MARKET_ID or market_name not in SPORTYBET_1X2_MARKET_NAMES:
        return None
    if raw_market.get("active") is not True or raw_market.get("specifier") not in (None, "", "0"):
        return None
    normalized_outcomes = []
    seen = set()
    for raw in raw_market.get("outcomes", []):
        if not isinstance(raw, dict):
            return None
        outcome_id = str(raw.get("outcome_id") or "").strip()
        expected = SPORTYBET_1X2_OUTCOME_IDS.get(outcome_id)
        label = re.sub(r"[^a-z0-9]+", " ", str(raw.get("name") or "").casefold()).strip()
        allowed_labels = {
            "1": {"1", "home", "1 home", "home win"},
            "2": {"x", "draw", "x draw", "draw x"},
            "3": {"2", "away", "2 away", "away win"},
        }
        if expected is None or label not in allowed_labels[outcome_id] or outcome_id in seen:
            return None
        try:
            odds = float(raw.get("odds"))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(odds) or odds <= 1:
            return None
        seen.add(outcome_id)
        normalized_outcomes.append({
            "outcome_id": outcome_id, "outcome": expected,
            "odds": odds, "active": raw.get("active") is True,
        })
    if seen != set(SPORTYBET_1X2_OUTCOME_IDS):
        return None
    return {
        "event_id": str(event_id or "").strip(),
        "market_id": SPORTYBET_1X2_MARKET_ID,
        "market_type": "1X2", "market_name": market_name,
        "active": True, "specifier": None,
        "captured_at": captured_at, "source": source,
        "taxonomy_verified": True, "outcomes": normalized_outcomes,
    }


def _parse_aware(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is missing.")
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must include an explicit timezone offset.")
    return parsed.astimezone(timezone.utc)


def _same_text(left, right):
    return str(left or "").strip().casefold() == str(right or "").strip().casefold()


def evaluate_1x2_selection(*, discovered_fixture: dict, provider_event: dict,
                           market: dict, outcome_id: str,
                           independent_probabilities: dict,
                           model_validation: dict,
                           now: datetime | None = None) -> dict:
    """Approve only a modal 1X2 outcome with exact identities, fresh price and +EV."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware.")
    now = now.astimezone(timezone.utc)
    blockers = []

    fixture_id = str(discovered_fixture.get("event_id") or "").strip()
    provider_id = str(provider_event.get("event_id") or "").strip()
    market_event_id = str(market.get("event_id") or "").strip()
    market_id = str(market.get("market_id") or "").strip()
    outcome_id = str(outcome_id or "").strip()

    if not fixture_id or not provider_id or not market_event_id:
        blockers.append("Missing discovered or provider event ID.")
    if not market_id:
        blockers.append("Missing exact provider market ID.")
    if not outcome_id:
        blockers.append("Missing exact provider outcome ID.")

    if str(discovered_fixture.get("status") or "").upper() not in ("SCHEDULED", "STATUS_SCHEDULED"):
        blockers.append("Discovered fixture is not scheduled.")
    if str(provider_event.get("status") or "").upper() not in ("SCHEDULED", "STATUS_SCHEDULED", "OPEN"):
        blockers.append("Provider event is not open for pre-match selection.")
    if not _same_text(discovered_fixture.get("league"), provider_event.get("competition")):
        blockers.append("Competition does not reconcile exactly.")
    if not _same_text(discovered_fixture.get("home"), provider_event.get("home")):
        blockers.append("Home team does not reconcile exactly.")
    if not _same_text(discovered_fixture.get("away"), provider_event.get("away")):
        blockers.append("Away team does not reconcile exactly.")
    if market_event_id != provider_id:
        blockers.append("Market event ID does not match the provider event ID.")
    if not _same_text(provider_event.get("source"), "SportyBet"):
        blockers.append("Provider event is not sourced from SportyBet.")
    if not _same_text(market.get("source"), "SportyBet"):
        blockers.append("Market price is not sourced from SportyBet.")

    try:
        fixture_kickoff = _parse_aware(discovered_fixture.get("kickoff"), "Discovered kickoff")
        provider_kickoff = _parse_aware(provider_event.get("kickoff"), "Provider kickoff")
        if abs((fixture_kickoff - provider_kickoff).total_seconds()) > MAX_EVENT_KICKOFF_DIFFERENCE_SECONDS:
            blockers.append("Kickoff does not reconcile within the 60-second event-identity tolerance.")
        if fixture_kickoff <= now:
            blockers.append("Fixture has already started; pre-match approval is blocked.")
    except ValueError as exc:
        blockers.append(str(exc))

    if str(market.get("market_type") or "").strip().upper() != "1X2":
        blockers.append("Provider market is not explicitly classified as 1X2.")
    if market_id != SPORTYBET_1X2_MARKET_ID or market.get("taxonomy_verified") is not True:
        blockers.append("Provider market ID/outcome taxonomy is not verified as SportyBet full-time 1X2.")
    if market.get("active") is not True:
        blockers.append("Provider 1X2 market is not active.")
    if market.get("specifier") not in (None, "", "0"):
        blockers.append("Unexpected 1X2 market specifier; exact market definition is unresolved.")

    outcomes = market.get("outcomes") if isinstance(market.get("outcomes"), list) else []
    outcomes = [item for item in outcomes if isinstance(item, dict)]
    selected = next((item for item in outcomes
                     if str(item.get("outcome_id") or "").strip() == outcome_id), None)
    if selected is None:
        blockers.append("Outcome ID is not present in the reconciled provider market.")
        selected = {}
    outcome = str(selected.get("outcome") or "").strip().lower()
    expected_outcome = SPORTYBET_1X2_OUTCOME_IDS.get(outcome_id)
    if outcome not in OUTCOMES or outcome != expected_outcome:
        blockers.append("Provider outcome ID does not match the verified home/draw/away taxonomy.")
    if selected.get("active") is not True:
        blockers.append("Selected provider outcome is not active.")

    try:
        odds = float(selected.get("odds"))
        if not math.isfinite(odds) or not MIN_ODDS <= odds <= MAX_ODDS:
            blockers.append("Current odds are outside the inclusive 2.00–4.00 range.")
    except (TypeError, ValueError):
        odds = None
        blockers.append("Selected outcome has no valid decimal odds.")

    try:
        captured_at = _parse_aware(market.get("captured_at"), "Market price capture timestamp")
        price_age = now - captured_at
        if price_age < timedelta(seconds=0) or price_age > MAX_PRICE_AGE:
            blockers.append("Market price is not current; required age is 0–15 minutes.")
    except ValueError as exc:
        captured_at, price_age = None, None
        blockers.append(str(exc))

    model_is_validated = isinstance(model_validation, dict) and model_validation.get("eligible") is True
    if not model_is_validated:
        blockers.append("Independent competition-specific model has not passed calibration and holdout gates.")
    try:
        probabilities = {key: float(independent_probabilities[key]) for key in OUTCOMES}
        if any(not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities.values()):
            raise ValueError
        if abs(sum(probabilities.values()) - 1.0) > 1e-6:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        probabilities = {}
        blockers.append("Independent home/draw/away probabilities are missing or invalid.")

    probability = probabilities.get(outcome) if outcome in OUTCOMES else None
    if probabilities and outcome in OUTCOMES:
        modal = max(probabilities, key=probabilities.get)
        if outcome != modal:
            blockers.append("Selected outcome is not the independent model's modal 1X2 outcome.")
    else:
        modal = None

    expected_value = probability * odds - 1 if probability is not None and odds is not None else None
    if expected_value is not None and expected_value <= 0:
        blockers.append("Expected value is not positive at the verified current price.")

    return {
        "approved": not blockers,
        "approval_status": "approved" if not blockers else "blocked",
        "blockers": blockers,
        "fixture_event_id": fixture_id or None,
        "provider_event_id": provider_id or None,
        "market_id": market_id or None,
        "outcome_id": outcome_id or None,
        "outcome": outcome or None,
        "modal_outcome": modal,
        "independent_probability": probability,
        "decimal_odds": odds,
        "expected_value_per_unit_stake": expected_value,
        "price_captured_at": captured_at.isoformat() if captured_at else None,
        "price_age_seconds": price_age.total_seconds() if price_age is not None else None,
        "event_reconciled": not any("reconcile" in item.lower() or "event id" in item.lower()
                                    or "team does not" in item.lower() or "competition does" in item.lower()
                                    or "provider event" in item.lower()
                                    for item in blockers),
        "market_reconciled": not any("market" in item.lower() or "outcome" in item.lower()
                                     or "specifier" in item.lower() for item in blockers),
        "model_validated": model_is_validated,
        "positive_ev": expected_value is not None and expected_value > 0,
        "wager_placed": False,
    }
