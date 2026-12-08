import pytest
from predictivewinning.markets import estimate_market_probability, market_catalog

RATES = {"home_xg": 1.55, "away_xg": 1.05,
         "home_corners_rate": 5.2, "away_corners_rate": 4.1,
         "home_cards_rate": 1.8, "away_cards_rate": 2.2,
         "home_1h_xg": 0.7, "away_1h_xg": 0.4,
         "home_2h_xg": 0.85, "away_2h_xg": 0.65}


def test_goal_market_probabilities_are_bounded():
    for market in market_catalog(RATES):
        assert 0 < market["probability"] < 1


def test_btts_yes_and_no_complement():
    yes = estimate_market_probability("both_teams_to_score", "Yes", None, RATES)
    no = estimate_market_probability("both_teams_to_score", "No", None, RATES)
    assert yes + no == pytest.approx(1.0)


def test_corners_use_their_own_rates():
    p = estimate_market_probability("total_corners", "Over", 8.5, RATES)
    assert 0 < p < 1


def test_cards_fail_closed_without_independent_rates():
    with pytest.raises(ValueError, match="Missing independently estimated rate"):
        estimate_market_probability("total_cards", "Over", 3.5,
                                     {"home_xg": 1.4, "away_xg": 1.1})


def test_integer_lines_rejected_to_avoid_unmodelled_pushes():
    with pytest.raises(ValueError, match="half-point"):
        estimate_market_probability("total_goals", "Over", 2.0, RATES)


def test_unknown_markets_fail_closed():
    with pytest.raises(ValueError, match="Unsupported"):
        estimate_market_probability("first_player_to_score", "Player A", None, RATES)


def test_corners_and_cards_do_not_require_goal_xg():
    rates = {"home_corners_rate":5.0,"away_corners_rate":4.2,
             "home_cards_rate":1.8,"away_cards_rate":2.0}
    assert 0 < estimate_market_probability("total_corners","Over",8.5,rates) < 1
    assert 0 < estimate_market_probability("total_cards","Over",3.5,rates) < 1


def test_first_half_market_uses_independent_half_time_rates():
    rates = {"home_first_half_goals_rate":0.7,"away_first_half_goals_rate":0.4,
             "first_half_goals_over_0_5":0.63}
    assert estimate_market_probability("first_half_total_goals","Over",0.5,rates) == pytest.approx(.63)
    assert estimate_market_probability("first_half_total_goals","Under",0.5,rates) == pytest.approx(.37)


def test_calibrated_corners_probability_overrides_raw_poisson():
    rates = {"home_corners_rate":5.0,"away_corners_rate":4.2,
             "corners_over_8_5":0.71}
    assert estimate_market_probability("total_corners","Over",8.5,rates) == pytest.approx(.71)


def test_first_five_minute_goal_yes_no_are_complementary():
    rates = {"first5_goal_yes": 0.17}
    yes = estimate_market_probability("first_5_minutes_goal", "Yes", None, rates)
    no = estimate_market_probability("first_5_minutes_goal", "No", None, rates)
    assert yes == pytest.approx(.17)
    assert no == pytest.approx(.83)
    assert yes + no == pytest.approx(1.0)


def test_descriptive_first_five_market_label_is_recognized():
    assert estimate_market_probability("Goal in First 5 Minutes", "No Goal", None,
                                       {"first5_goal_yes": .12}) == pytest.approx(.88)
