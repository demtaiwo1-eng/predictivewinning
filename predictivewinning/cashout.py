"""Fail-closed, read-only evaluator for genuine SportyBet cash-out offers."""
from __future__ import annotations
import math
from datetime import datetime, timezone
from typing import Any


def _timestamp(value: Any) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Timestamps must be ISO-8601.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Timestamps must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be numeric, not boolean.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be numeric.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite.")
    return result


def evaluate_cashout(ticket: dict[str, Any]) -> dict[str, Any]:
    required = ("provider", "ticket_id", "observed_at", "cashout_offer", "potential_return")
    missing = [key for key in required if key not in ticket]
    if missing:
        raise ValueError("Missing required cash-out fields: " + ", ".join(missing))
    if str(ticket["provider"]).strip().casefold() != "sportybet":
        raise ValueError("Only explicitly identified SportyBet offers are supported.")
    ticket_id = str(ticket["ticket_id"]).strip()
    if not ticket_id:
        raise ValueError("ticket_id must not be empty.")

    observed = _timestamp(ticket["observed_at"])
    now = datetime.now(timezone.utc)
    age = (now - observed).total_seconds()
    if age < -30:
        raise ValueError("Cash-out observation timestamp is in the future.")
    if age > 120:
        raise ValueError("Cash-out offer is stale; refresh it in the provider interface.")

    offer = _number(ticket["cashout_offer"], "cashout_offer")
    payout = _number(ticket["potential_return"], "potential_return")
    if offer < 0 or payout <= 0 or offer > payout:
        raise ValueError("Cash-out offer and potential return must be valid; offer cannot exceed payout.")

    source = str(ticket.get("probability_source", "")).strip()
    if not source or ticket.get("probabilities_independently_validated") is not True:
        raise ValueError("Remaining-ticket probability evidence is not independently validated.")

    # Prefer an independently modelled joint probability for correlated legs.
    if "joint_remaining_probability" in ticket:
        joint = _number(ticket["joint_remaining_probability"], "joint_remaining_probability")
        if not 0 < joint < 1:
            raise ValueError("joint_remaining_probability must be in (0, 1).")
        probability_method = "independently_validated_joint_model"
    else:
        probabilities = ticket.get("remaining_leg_probabilities")
        if not isinstance(probabilities, list) or not probabilities:
            raise ValueError("Provide a joint probability or per-leg probabilities.")
        if ticket.get("remaining_legs_independent") is not True:
            raise ValueError("Per-leg multiplication requires explicit evidence that remaining legs are independent.")
        probabilities = [_number(p, "remaining_leg_probability") for p in probabilities]
        if any(p <= 0 or p >= 1 for p in probabilities):
            raise ValueError("Every remaining-leg probability must be in (0, 1).")
        joint = math.prod(probabilities)
        probability_method = "product_of_independent_leg_probabilities"

    hold = payout * joint
    difference = offer - hold

    # History is a record of previous observed offers, never proof that an old
    # offer remains available. The current offer is always separately refreshed.
    history = ticket.get("offer_history", [])
    if not isinstance(history, list):
        raise ValueError("offer_history must be a list.")
    historical_values = []
    for item in history:
        if not isinstance(item, dict) or "observed_at" not in item or "cashout_offer" not in item:
            raise ValueError("Each history item needs observed_at and cashout_offer.")
        if item.get("ticket_id", ticket_id) != ticket_id:
            raise ValueError("Offer history contains a different ticket.")
        historical_time = _timestamp(item["observed_at"])
        historical_offer = _number(item["cashout_offer"], "historical cashout_offer")
        if historical_time > now.replace(microsecond=0) and (historical_time - now).total_seconds() > 30:
            raise ValueError("Historical offer timestamp is in the future.")
        if historical_offer < 0 or historical_offer > payout:
            raise ValueError("Historical cash-out offer is outside valid payout bounds.")
        historical_values.append(historical_offer)

    best_seen = max([offer, *historical_values])
    return {
        "status": "evaluated_read_only",
        "ticket_id": ticket_id,
        "provider": "SportyBet",
        "observed_at": observed.isoformat(),
        "offer_age_seconds": round(max(0.0, age), 2),
        "cashout_offer": round(offer, 2),
        "potential_return": round(payout, 2),
        "joint_remaining_probability": round(joint, 8),
        "probability_method": probability_method,
        "estimated_hold_value": round(hold, 2),
        "offer_minus_estimated_hold_value": round(difference, 2),
        "best_cashout_observed_for_ticket": round(best_seen, 2),
        "current_offer_is_best_observed": offer >= best_seen,
        "advisory": (
            "cashout_offer_at_or_above_estimated_hold_value"
            if difference >= 0 else "estimated_hold_value_exceeds_offer"
        ),
        "automatic_cashout": False,
        "provider_offer_verified_by_adapter": False,
        "cashout_executed": False,
        "wager_placed": False,
        "limitations": [
            "Private account offers are not retrieved by the public fixture adapter.",
            "A historical best offer is not proof that it remains available.",
            "Expected hold value depends on calibrated, independent probability evidence.",
            "Offers can fall or disappear; no future maximum can be guaranteed.",
            "Final acceptance remains manual in SportyBet."
        ]
    }
