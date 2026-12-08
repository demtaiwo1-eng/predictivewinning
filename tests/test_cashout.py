from datetime import datetime, timezone
import pytest
from predictivewinning.cashout import evaluate_cashout


def ticket(**overrides):
    value = {
        "provider": "SportyBet", "ticket_id": "TEST-123",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "cashout_offer": 50, "potential_return": 200,
        "remaining_leg_probabilities": [0.8, 0.5],
        "remaining_legs_independent": True,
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


def test_independently_validated_joint_model_handles_correlated_legs():
    result = evaluate_cashout(ticket(
        remaining_leg_probabilities=None,
        joint_remaining_probability=0.31,
        remaining_legs_independent=False,
    ))
    assert result["joint_remaining_probability"] == 0.31
    assert result["probability_method"] == "independently_validated_joint_model"


def test_best_observed_offer_is_tracked_but_not_treated_as_live():
    history = [{"observed_at": "2026-12-07T12:00:00Z", "cashout_offer": 75}]
    result = evaluate_cashout(ticket(offer_history=history, cashout_offer=60))
    assert result["best_cashout_observed_for_ticket"] == 75
    assert result["current_offer_is_best_observed"] is False
    assert result["cashout_executed"] is False


@pytest.mark.parametrize("override", [
    {"provider": "OtherBook"}, {"cashout_offer": 201},
    {"remaining_leg_probabilities": [1.2]},
    {"probabilities_independently_validated": False},
    {"probability_source": ""},
    {"observed_at": "2026-01-01T00:00:00"},
    {"remaining_legs_independent": False},
    {"cashout_offer": True},
])
def test_invalid_or_unverified_inputs_fail_closed(override):
    with pytest.raises(ValueError):
        evaluate_cashout(ticket(**override))


def test_stale_offer_is_rejected():
    with pytest.raises(ValueError, match="stale"):
        evaluate_cashout(ticket(observed_at="2020-01-01T00:00:00Z"))


def test_history_rejects_different_ticket():
    with pytest.raises(ValueError, match="different ticket"):
        evaluate_cashout(ticket(offer_history=[{
            "ticket_id": "OTHER", "observed_at": "2026-12-07T12:00:00Z",
            "cashout_offer": 90,
        }]))
