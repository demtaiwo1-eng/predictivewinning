import pytest
from predictivewinning.model import market_probabilities, implied_probability, expected_value, accumulator_odds


def test_market_probabilities_are_bounded_and_1x2_sums():
    markets = market_probabilities(1.4, 1.1)
    assert all(0 <= p <= 1 for p in markets.values())
    assert sum(markets[k] for k in ("home_win", "draw", "away_win")) == pytest.approx(1, abs=1e-8)


def test_goal_market_ordering():
    markets = market_probabilities(1.4, 1.1)
    assert markets["over_1_5"] >= markets["over_2_5"] >= markets["over_3_5"]


def test_odds_calculations():
    assert implied_probability(2.0) == pytest.approx(.5)
    assert expected_value(.6, 2.0) == pytest.approx(.2)
    assert accumulator_odds([2.0, 3.0, 4.0]) == pytest.approx(24.0)


def test_invalid_odds_rejected():
    with pytest.raises(ValueError):
        implied_probability(1)
