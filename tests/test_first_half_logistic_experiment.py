from datetime import date, timedelta

from scripts.experiment_first_half_logistic import experiment, fit_logistic, predict_logistic


def test_logistic_candidate_uses_train_only_and_runs_frozen_chronological_holdout():
    rows = []
    start = date(2025, 1, 1)
    outcomes = [(0, 0), (1, 0), (1, 1), (0, 2)]
    for index in range(500):
        home_ht, away_ht = outcomes[index % len(outcomes)]
        rows.append({
            "date": start + timedelta(days=index),
            "competition": "ENG_1_premier-league",
            "home_team": "Alpha",
            "away_team": "Beta",
            "home_corners": None,
            "away_corners": None,
            "home_cards": None,
            "away_cards": None,
            "half_time_home_goals": home_ht,
            "half_time_away_goals": away_ht,
            "first5_goal": None,
        })

    result = experiment(rows)
    market = result["competitions"]["ENG_1_premier-league"]["first_half_goals_over_0_5"]
    assert "strict frozen chronological" in result["split"]
    assert market["train_matches"] >= 100
    assert market["calibration_matches"] >= 30
    assert market["test_matches"] >= 50
    assert "poisson_passed" in market
    assert market["promotion_status"] == "research_only_not_used_by_production_model"


def test_logistic_fit_is_deterministic_and_probabilities_are_bounded():
    x = [[0.1, 0.2], [0.2, 0.1], [0.8, 0.9], [0.9, 0.8]] * 10
    y = [0, 0, 1, 1] * 10
    model = fit_logistic(x, y)
    first = predict_logistic(model, x)
    second = predict_logistic(model, x)
    assert first == second
    assert all(0.0 <= probability <= 1.0 for probability in first)
