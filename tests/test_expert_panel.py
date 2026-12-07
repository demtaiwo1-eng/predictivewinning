from datetime import datetime, timezone, timedelta

from scripts.run_expert_panel import review_selection, review_selections


def sample():
    now = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    return now, {
        "event_id": "event-1",
        "market_id": "166",
        "specifier": "total=8.5",
        "outcome_id": "12",
        "home_team": "Alpha",
        "away_team": "Beta",
        "competition": "Serie A",
        "kickoff": (now + timedelta(hours=3)).isoformat(),
        "market_name": "Corners - Over/Under",
        "selection": "Over 8.5",
        "odds": 3.1,
        "model_probability": 0.6,
        "expected_value": 0.86,
        "model_market_key": "corners_over_8_5",
        "model_validation": {
            "passed": True,
            "test_matches": 80,
            "calibration_matches": 45,
            "brier": 0.12,
            "baseline_brier": 0.18,
            "log_loss": 0.38,
            "baseline_log_loss": 0.52,
            "ece": 0.03,
            "data_age_days": 2,
        },
    }


def test_forty_perspectives_pass_only_with_complete_strong_evidence():
    now, row = sample()
    report = review_selection(row, now)
    assert report["panel_size"] == 40
    assert report["passed"] is True
    assert report["booking_authorization"] is False
    assert report["wager_placed"] is False
    assert all(team["reviewer_count"] == 10 for team in report["team_results"].values())
    assert all(team["passed"] for team in report["team_results"].values())


def test_panel_blocks_failed_calibration_and_missing_fixture_context():
    now, row = sample()
    row["model_validation"]["ece"] = 0.08
    row["home_team"] = ""
    report = review_selection(row, now)
    assert report["passed"] is False
    assert report["team_results"]["statisticians"]["passed"] is False
    assert report["team_results"]["game_analysts"]["passed"] is False


def test_panel_does_not_exceed_twelve_or_pad_shortlist():
    now, row = sample()
    report = review_selections([row] * 15, now)
    assert report["reviewed_selection_count"] == 12
    assert report["maximum_selection_count"] == 12
    assert len(report["approved_selections"]) == 12


def test_explicit_empty_specifier_is_valid_for_unsplit_market():
    now, row = sample()
    row["specifier"] = None
    report = review_selection(row, now)
    assert report["team_results"]["game_analysts"]["reviews"][8]["passed"] is True
