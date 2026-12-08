"""Fail-closed cash-out offer evaluator; read-only and advisory only."""
from __future__ import annotations
import math
from datetime import datetime, timezone
from typing import Any

def evaluate_cashout(ticket: dict[str, Any]) -> dict[str, Any]:
    required = ("provider", "ticket_id", "observed_at", "cashout_offer", "potential_return", "remaining_leg_probabilities")
    missing = [key for key in required if key not in ticket]
    if missing:
        raise ValueError("Missing required cash-out fields: " + ", ".join(missing))
    if str(ticket["provider"]).strip().casefold() != "sportybet":
        raise ValueError("Only explicitly identified SportyBet offers are supported.")
    if not str(ticket["ticket_id"]).strip():
        raise ValueError("ticket_id must not be empty.")
    try:
        observed = datetime.fromisoformat(str(ticket["observed_at"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("observed_at must be an ISO-8601 timestamp.") from exc
    if observed.tzinfo is None or observed.utcoffset() is None:
        raise ValueError("observed_at must include a timezone.")
    age = (datetime.now(timezone.utc) - observed.astimezone(timezone.utc)).total_seconds()
    if age < -30:
        raise ValueError("Cash-out observation timestamp is in the future.")
    if age > 120:
        raise ValueError("Cash-out offer is stale; refresh it in the provider interface.")
    try:
        offer = float(ticket["cashout_offer"])
        payout = float(ticket["potential_return"])
        probabilities = [float(p) for p in ticket["remaining_leg_probabilities"]]
    except (TypeError, ValueError) as exc:
        raise ValueError("Offer, potential return and probabilities must be numeric.") from exc
    if not math.isfinite(offer) or not math.isfinite(payout) or offer < 0 or payout <= 0 or offer > payout:
        raise ValueError("Cash-out offer and potential return must be finite and valid.")
    if not probabilities or any(not math.isfinite(p) or p <= 0 or p >= 1 for p in probabilities):
        raise ValueError("Provide an independently estimated probability in (0, 1) for every remaining leg.")
    if ticket.get("probabilities_independently_validated") is not True:
        raise ValueError("Remaining-leg probabilities lack independent validation.")
    if not str(ticket.get("probability_source", "")).strip():
        raise ValueError("A probability source reference is required.")
    joint = math.prod(probabilities)
    hold = payout * joint
    difference = offer - hold
    return {
        "status": "evaluated_read_only", "ticket_id": str(ticket["ticket_id"]),
        "provider": "SportyBet", "observed_at": observed.astimezone(timezone.utc).isoformat(),
        "offer_age_seconds": round(max(0.0, age), 2), "cashout_offer": round(offer, 2),
        "potential_return": round(payout, 2), "remaining_leg_count": len(probabilities),
        "joint_remaining_probability": round(joint, 8), "estimated_hold_value": round(hold, 2),
        "offer_minus_estimated_hold_value": round(difference, 2),
        "advisory": "cashout_offer_at_or_above_estimated_hold_value" if difference >= 0 else "estimated_hold_value_exceeds_offer",
        "automatic_cashout": False, "provider_offer_verified_by_adapter": False,
        "cashout_executed": False, "wager_placed": False,
        "limitations": [
            "This evaluator does not retrieve private account cash-out offers.",
            "Theoretical hold value depends on independent probability quality.",
            "Cash-out offers can change or disappear; no future maximum can be guaranteed.",
            "Confirm the exact amount and accept manually in SportyBet if you choose."
        ]
    }
