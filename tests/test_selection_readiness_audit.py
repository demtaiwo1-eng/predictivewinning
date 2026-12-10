from datetime import date
import csv
import json

from scripts.selection_readiness_audit import (
    audit_csv,
    audit_live_scan,
    audit_model_report,
    audit_model_artifact,
    audit_report_coverage,
    build_actions,
)


def test_csv_audit_counts_market_specific_labels_and_freshness(tmp_path):
    path = tmp_path / "history.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "date", "competition", "home_team", "away_team",
                "home_corners", "away_corners", "home_cards", "away_cards",
                "half_time_home_goals", "half_time_away_goals", "first5_goal",
            ],
        )
        writer.writeheader()
        writer.writerow({
            "date": date.today().isoformat(),
            "competition": "Test League",
            "home_team": "Alpha",
            "away_team": "Beta",
            "home_corners": "5", "away_corners": "4",
            "home_cards": "1", "away_cards": "2",
            "half_time_home_goals": "0", "half_time_away_goals": "1",
            "first5_goal": "0",
        })

    report = audit_csv(path)
    league = report["competitions"]["Test League"]
    assert report["available"] is True
    assert league["features"]["corners"]["labelled_matches"] == 1
    assert league["features"]["cards"]["labelled_matches"] == 1
    assert league["features"]["first_half_goals"]["labelled_matches"] == 1
    assert league["first5_labelled_matches"] == 1
    assert league["fresh_within_365_days"] is True


def test_model_audit_preserves_gate_results_and_reasons():
    report = audit_model_report({
        "competition_metrics": {
            "ITA_Serie_A": {
                "corners_over_8_5": {
                    "deployment_gate": {
                        "passed": False,
                        "test_matches": 31,
                        "calibration_matches": 10,
                        "brier": 0.26,
                        "baseline_brier": 0.24,
                        "log_loss": 0.72,
                        "baseline_log_loss": 0.69,
                        "ece": 0.17,
                        "data_age_days": 1,
                        "reasons": ["insufficient holdout", "poor calibration"],
                    }
                }
            }
        }
    })
    market = report["markets"]["ITA_Serie_A:corners_over_8_5"]
    assert report["market_count"] == 1
    assert report["passed_count"] == 0
    assert market["test_matches"] == 31
    assert market["reasons"] == ["insufficient holdout", "poor calibration"]


def test_compact_model_artifact_is_sufficient_for_readiness_audit():
    report = audit_model_artifact({
        "history_encoding": "decayed_sufficient_statistics_v1",
        "market_gates": {
            "ITA_1_serie-a": {
                "first5_goal": False,
                "test_matches": 70,
                "data_age_days": 10,
                "reasons": ["first-five holdout failed"],
                "first_half_goals_over_1_5": {
                    "passed": True,
                    "test_matches": 70,
                    "calibration_matches": 40,
                    "brier": 0.20,
                    "baseline_brier": 0.21,
                    "log_loss": 0.59,
                    "baseline_log_loss": 0.61,
                    "ece": 0.02,
                    "data_age_days": 10,
                    "reasons": [],
                },
            }
        },
    })
    assert report is not None
    assert report["available"] is True
    assert report["passed_count"] == 1
    assert report["markets"]["ITA_1_serie-a:first_half_goals_over_1_5"]["passed"] is True
    assert report["markets"]["ITA_1_serie-a:first5_goal_yes_no"]["passed"] is False


def test_live_scan_audit_counts_blockers_and_never_claims_code():
    report = audit_live_scan({
        "captured_at": "2026-12-06T12:00:00Z",
        "fixture_count": 12,
        "approved_selection_count": 0,
        "research_only_count": 2,
        "blocked_value_or_price_count": 1,
        "minimum_odds": 2.8,
        "research_only": [
            {"blocked_reason": "model_gate_failed"},
            {"blocked_reason": "model_gate_failed"},
        ],
        "blocked_value_or_price": [{"blocked_reason": "below_minimum_odds"}],
    })
    assert report["research_blockers"] == {"model_gate_failed": 2}
    assert report["price_value_blockers"] == {"below_minimum_odds": 1}
    assert report["booking_code_created"] is False


def test_missing_inputs_produce_actionable_safe_recommendations(tmp_path):
    csv_report = audit_csv(tmp_path / "missing.csv")
    model_report = audit_model_report(None)
    live_report = audit_live_scan(None)
    actions = build_actions(csv_report, model_report, live_report, tmp_path / "no-license.json")
    assert actions
    assert any("licence manifest" in item["action"] for item in actions)
    assert any("historical event CSV" in item["action"] for item in actions)
    assert any("chronological holdout" in item["action"] for item in actions)



def test_report_summary_replaces_intentionally_ephemeral_raw_csv():
    report = audit_report_coverage({
        "sample": {"total": 15906, "competition_splits": {"ENG_3_league-one": {"train_end_exclusive": "2026-10-01"}}},
        "feature_coverage": {"corners": 2466, "cards": 2466, "first_half_goals": 2636},
        "competition_metrics": {"ENG_3_league-one": {"first5_goal_yes_no": {"deployment_gate": {"latest_data_date": "2026-12-05", "data_age_days": 1}}}},
    })
    assert report["available"] is True
    assert report["summary_only"] is True
    assert report["total_match_rows"] == 15906
    assert report["feature_coverage_totals"]["corners"] == 2466
    assert report["competitions"]["ENG_3_league-one"]["data_age_days"] == 1


def test_near_pass_market_is_prioritised_without_changing_gate():
    report = audit_model_report({
        "competition_metrics": {
            "ENG_3_league-one": {
                "cards_over_4_5": {
                    "deployment_gate": {
                        "passed": False,
                        "test_matches": 40,
                        "calibration_matches": 37,
                        "brier": 0.2357,
                        "baseline_brier": 0.2398,
                        "log_loss": 0.6647,
                        "baseline_log_loss": 0.6739,
                        "ece": 0.0278,
                        "data_age_days": 1,
                        "reasons": ["fewer than 50 out-of-sample matches"],
                    }
                }
            }
        }
    })
    assert report["passed_count"] == 0
    assert report["near_pass_count"] == 1
    assert report["near_pass_markets"][0]["market"] == "cards_over_4_5"
    assert report["near_pass_markets"][0]["test_matches"] == 40
