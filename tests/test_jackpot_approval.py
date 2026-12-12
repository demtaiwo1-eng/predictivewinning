from datetime import datetime, timedelta, timezone

import pytest

from predictivewinning.jackpot_approval import evaluate_1x2_selection


def records(now=None):
    now = now or datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    kickoff = (now + timedelta(days=1)).isoformat()
    discovered = {
        "event_id": "espn-event-1", "league": "ENG_1_premier-league",
        "home": "Home FC", "away": "Away FC", "kickoff": kickoff,
        "status": "STATUS_SCHEDULED",
    }
    provider = {
        "event_id": "sporty-event-9", "competition": "ENG_1_premier-league",
        "home": "Home FC", "away": "Away FC", "kickoff": kickoff,
        "status": "OPEN", "source": "SportyBet",
    }
    market = {
        "event_id": "sporty-event-9", "market_id": "market-1", "source": "SportyBet",
        "market_type": "1X2", "active": True, "specifier": None,
        "captured_at": (now - timedelta(minutes=5)).isoformat(),
        "outcomes": [
            {"outcome_id": "out-home", "outcome": "home", "odds": 2.2, "active": True},
            {"outcome_id": "out-draw", "outcome": "draw", "odds": 3.4, "active": True},
            {"outcome_id": "out-away", "outcome": "away", "odds": 3.6, "active": True},
        ],
    }
    probabilities = {"home": 0.55, "draw": 0.27, "away": 0.18}
    validation = {"eligible": True, "model_version": "competition-1x2-poisson-elo-v1"}
    return discovered, provider, market, probabilities, validation, now


def evaluate(*, outcome_id="out-home", **changes):
    discovered, provider, market, probabilities, validation, now = records()
    for target, updates in changes.items():
        {"discovered": discovered, "provider": provider, "market": market,
         "probabilities": probabilities, "validation": validation}[target].update(updates)
    return evaluate_1x2_selection(
        discovered_fixture=discovered, provider_event=provider, market=market,
        outcome_id=outcome_id, independent_probabilities=probabilities,
        model_validation=validation, now=now,
    )


def test_exact_reconciled_modal_selection_with_fresh_price_and_positive_ev_passes():
    result = evaluate()
    assert result["approved"] is True
    assert result["approval_status"] == "approved"
    assert result["event_reconciled"] is True
    assert result["market_reconciled"] is True
    assert result["model_validated"] is True
    assert result["positive_ev"] is True
    assert result["expected_value_per_unit_stake"] == pytest.approx(0.21)
    assert result["wager_placed"] is False


def test_provider_event_team_mismatch_is_blocked():
    result = evaluate(provider={"home": "Different FC"})
    assert result["approved"] is False
    assert any("Home team" in reason for reason in result["blockers"])


def test_market_event_id_mismatch_is_blocked():
    result = evaluate(market={"event_id": "different-provider-event"})
    assert result["approved"] is False
    assert any("Market event ID" in reason for reason in result["blockers"])


def test_missing_exact_market_or_outcome_id_is_blocked():
    result = evaluate(market={"market_id": ""})
    assert result["approved"] is False
    assert any("market ID" in reason for reason in result["blockers"])
    result = evaluate(outcome_id="unknown-outcome")
    assert result["approved"] is False
    assert any("Outcome ID" in reason for reason in result["blockers"])


@pytest.mark.parametrize("odds", [1.99, 4.01])
def test_odds_outside_inclusive_two_to_four_range_are_blocked(odds):
    result = evaluate(market={"outcomes": [
        {"outcome_id": "out-home", "outcome": "home", "odds": odds, "active": True}
    ]})
    assert result["approved"] is False
    assert any("2.00–4.00" in reason for reason in result["blockers"])


def test_stale_and_future_market_prices_are_blocked():
    stale = (datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc) - timedelta(minutes=16)).isoformat()
    result = evaluate(market={"captured_at": stale})
    assert result["approved"] is False
    assert any("0–15 minutes" in reason for reason in result["blockers"])
    future = (datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=1)).isoformat()
    result = evaluate(market={"captured_at": future})
    assert result["approved"] is False


def test_non_modal_outcome_is_not_selected_to_force_odds_range():
    result = evaluate(outcome_id="out-draw")
    assert result["approved"] is False
    assert any("modal 1X2 outcome" in reason for reason in result["blockers"])


def test_zero_or_negative_expected_value_is_blocked():
    result = evaluate(probabilities={"home": 0.40, "draw": 0.35, "away": 0.25})
    assert result["approved"] is False
    assert any("Expected value is not positive" in reason for reason in result["blockers"])


def test_unvalidated_model_cannot_approve_selection():
    result = evaluate(validation={"eligible": False})
    assert result["approved"] is False
    assert any("has not passed calibration" in reason for reason in result["blockers"])

def test_non_sportybet_provider_data_cannot_approve():
    result = evaluate(provider={"source": "third-party"}, market={"source": "third-party"})
    assert result["approved"] is False
    assert result["event_reconciled"] is False
    assert result["market_reconciled"] is False
    assert any("not sourced from SportyBet" in reason for reason in result["blockers"])


def test_inactive_market_and_outcome_are_blocked():
    result = evaluate(market={"active": False})
    assert result["approved"] is False
    assert any("market is not active" in reason for reason in result["blockers"])
    result = evaluate(market={"outcomes": [
        {"outcome_id": "out-home", "outcome": "home", "odds": 2.2, "active": False}
    ]})
    assert result["approved"] is False
    assert any("outcome is not active" in reason for reason in result["blockers"])
