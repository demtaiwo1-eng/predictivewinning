import csv

from scripts.market_data_gap_report import build_gap_report
from scripts.optimise_market_model import validation_score


def test_market_gap_report_counts_only_real_market_labels(tmp_path):
    path = tmp_path / "history.csv"
    fields = [
        "date", "competition", "home_team", "away_team",
        "home_corners", "away_corners", "home_cards", "away_cards",
        "half_time_home_goals", "half_time_away_goals", "first5_goal",
    ]
    rows = [
        {
            "date": "2026-12-01", "competition": "League X",
            "home_team": "Alpha", "away_team": "Beta",
            "home_corners": "5", "away_corners": "4",
            "home_cards": "", "away_cards": "",
            "half_time_home_goals": "0", "half_time_away_goals": "1",
            "first5_goal": "0",
        },
        {
            "date": "2026-12-02", "competition": "League X",
            "home_team": "Gamma", "away_team": "Delta",
            "home_corners": "bad", "away_corners": "3",
            "home_cards": "1", "away_cards": "2",
            "half_time_home_goals": "", "half_time_away_goals": "",
            "first5_goal": "",
        },
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    report = build_gap_report(path)
    league = report["competitions"]["League X"]
    assert league["markets"]["corners"]["labelled_matches"] == 1
    assert league["markets"]["cards"]["labelled_matches"] == 1
    assert league["markets"]["first_half_goals"]["labelled_matches"] == 1
    assert league["first5_goal"]["labelled_matches"] == 1
    assert league["markets"]["corners"]["to_100_labelled"] == 99
    assert "250 is a planning target" in league["markets"]["corners"]["note"]


def test_parameter_tuning_requires_multiple_validation_cohorts():
    report = {
        "competition_metrics": {
            f"League {i}": {
                "corners_over_8_5": {
                    "calibrated": {
                        "count": 40, "brier": 0.18, "log_loss": 0.52,
                        "ece_10_bins": 0.03,
                    },
                    "training_base_rate_baseline": {
                        "count": 40, "brier": 0.22, "log_loss": 0.61,
                    },
                    "calibration_matches": 35,
                }
            }
            for i in range(3)
        }
    }
    result = validation_score(report)
    assert result["adequate_evidence"] is True
    assert result["cohort_count"] == 3
    assert result["validation_matches"] == 120
    assert result["mean_score"] > 0


def test_parameter_tuning_refuses_to_rank_sparse_validation():
    result = validation_score({
        "competition_metrics": {
            "League X": {
                "cards_over_4_5": {
                    "calibrated": {
                        "count": 40, "brier": 0.20, "log_loss": 0.60,
                        "ece_10_bins": 0.02,
                    },
                    "training_base_rate_baseline": {
                        "count": 40, "brier": 0.22, "log_loss": 0.62,
                    },
                    "calibration_matches": 35,
                }
            }
        }
    })
    assert result["adequate_evidence"] is False
    assert "Need at least 3" in result["reason"]


def test_parameter_tuning_keeps_defaults_when_all_adequate_candidates_have_negative_skill():
    from scripts.optimise_market_model import select_candidate

    candidates = [
        {"decay": 0.88, "shrinkage": 2, "validation": {"adequate_evidence": True, "mean_score": -0.08}},
        {"decay": 0.94, "shrinkage": 5, "validation": {"adequate_evidence": True, "mean_score": -0.01}},
        {"decay": 0.97, "shrinkage": 10, "validation": {"adequate_evidence": True, "mean_score": -0.004}},
    ]
    chosen, reason = select_candidate(candidates)
    assert chosen is None
    assert "at or below the training baseline" in reason


def test_parameter_tuning_selects_only_positive_skill_candidate():
    from scripts.optimise_market_model import select_candidate

    candidates = [
        {"decay": 0.88, "shrinkage": 2, "validation": {"adequate_evidence": True, "mean_score": -0.02}},
        {"decay": 0.94, "shrinkage": 5, "validation": {"adequate_evidence": True, "mean_score": 0.01}},
        {"decay": 0.97, "shrinkage": 10, "validation": {"adequate_evidence": False, "mean_score": 0.90}},
    ]
    chosen, _ = select_candidate(candidates)
    assert chosen["decay"] == 0.94
    assert chosen["shrinkage"] == 5


def test_market_gap_report_tracks_freshness_per_market_label(tmp_path):
    path = tmp_path / "freshness.csv"
    fields = [
        "date", "competition", "home_team", "away_team",
        "home_corners", "away_corners", "home_cards", "away_cards",
        "half_time_home_goals", "half_time_away_goals", "first5_goal",
    ]
    rows = [
        {"date":"2024-01-01","competition":"League X","home_team":"A","away_team":"B",
         "home_corners":"5","away_corners":"4","home_cards":"1","away_cards":"1",
         "half_time_home_goals":"0","half_time_away_goals":"0","first5_goal":"0"},
        {"date":"2026-12-01","competition":"League X","home_team":"C","away_team":"D",
         "home_corners":"","away_corners":"","home_cards":"1","away_cards":"2",
         "half_time_home_goals":"1","half_time_away_goals":"0","first5_goal":"1"},
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    market = build_gap_report(path)["competitions"]["League X"]
    assert market["markets"]["corners"]["latest_label_date"] == "2024-01-01"
    assert market["markets"]["corners"]["fresh_within_365_days"] is False
    assert market["markets"]["cards"]["latest_label_date"] == "2026-12-01"
    assert market["markets"]["cards"]["fresh_within_365_days"] is True
