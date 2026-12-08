from datetime import datetime, timezone
import pytest
from predictivewinning.cashout import evaluate_cashout

def ticket(**overrides):
    value = {
        "provider": "SportyBet", "ticket_id": "TEST-123",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "cashout_offer": 50, "potential_return": 200,
        "remaining_leg_probabilities": [0.8, 0.5],
        "probabilities_independently_validated": True,
        "probability_source": "independent-model-report-123",
    }
    value.update(overrides)
    return value

def test_offer_below_hold_value_is_flagged_without_execution():
    result = evaluate_cashout(ticket())
    assert result["estimated_hold_value"] == 80
    assert result["advisory"] == "estimated_hold_value_exceeds_offer"
    assert result["automatic_cashout"] is False
    assert result["cashout_executed"] is False

def test_offer_above_hold_value_is_flagged_not_accepted():
    result = evaluate_cashout(ticket(cashout_offer=90))
    assert result["advisory"] == "cashout_offer_at_or_above_estimated_hold_value"
    assert result["cashout_executed"] is False

@pytest.mark.parametrize("override", [
    {"provider": "OtherBook"}, {"cashout_offer": 201},
    {"remaining_leg_probabilities": [1.2]},
    {"probabilities_independently_validated": False},
    {"probability_source": ""}, {"observed_at": "2026-01-01T00:00:00"},
])
def test_invalid_inputs_fail_closed(override):
    with pytest.raises(ValueError):
        evaluate_cashout(ticket(**override))

def test_stale_offer_is_rejected():
    with pytest.raises(ValueError, match="stale"):
        evaluate_cashout(ticket(observed_at="2020-01-01T00:00:00Z"))
