from datetime import datetime, timedelta
import csv

import pytest

from predictivewinning.historical_model import HistoricalTeamModel
from predictivewinning.jackpot_1x2 import (
    apply_temperature, load_1x2_matches, predict_1x2, scoreline_1x2,
    train_1x2_models,
)


def historical_rows(count=300):
    start = datetime(2024, 1, 1)
    rows = []
    for index in range(count):
        # Repeated, balanced outcomes exercise all three classes without
        # asserting that synthetic data can qualify a production competition.
        outcome = index % 3
        rows.append({
            "date": start + timedelta(days=index),
            "competition": "Test League",
            "home_team": "Home A" if index % 2 else "Home B",
            "away_team": "Away A" if index % 2 else "Away B",
            "home_goals": 2 if outcome == 0 else 1 if outcome == 1 else 0,
            "away_goals": 0 if outcome == 0 else 1 if outcome == 1 else 2,
        })
    return rows


def test_scoreline_1x2_is_normalized_and_uses_all_three_outcomes():
    probabilities = scoreline_1x2(1.55, 1.1)
    assert len(probabilities) == 3
    assert all(0 < value < 1 for value in probabilities)
    assert sum(probabilities) == pytest.approx(1.0)


def test_temperature_scaling_preserves_probability_simplex():
    values = apply_temperature([0.55, 0.25, 0.20], 1.3)
    assert all(0 < value < 1 for value in values)
    assert sum(values) == pytest.approx(1.0)


def test_loader_requires_explicit_score_labels(tmp_path):
    path = tmp_path / "incomplete.csv"
    path.write_text("date,competition,home_team,away_team\n2025-01-01,A,B,C\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        load_1x2_matches(path)


def test_loader_consolidates_identical_duplicate_historical_fixtures(tmp_path):
    path = tmp_path / "duplicates.csv"
    quarantine = tmp_path / "duplicates.json"
    path.write_text(
        "date,competition,home_team,away_team,home_goals,away_goals\n"
        "2025-01-01,League,A,B,1,0\n2025-01-01,League,A,B,1,0\n",
        encoding="utf-8",
    )
    rows = load_1x2_matches(path, quarantine_path=quarantine)
    audit = __import__("json").loads(quarantine.read_text(encoding="utf-8"))
    assert len(rows) == 1
    assert audit["consolidated_identical_duplicates"] == 1
    assert audit["quarantined_conflicting_fixtures"] == 0


def test_loader_excludes_all_copies_of_conflicting_scoreline_fixture(tmp_path):
    path = tmp_path / "conflicts.csv"
    quarantine = tmp_path / "conflicts.json"
    path.write_text(
        "date,competition,home_team,away_team,home_goals,away_goals\n"
        "2025-01-01,League,A,B,1,0\n"
        "2025-01-01,League,A,B,0,1\n"
        "2025-01-02,League,C,D,2,0\n",
        encoding="utf-8",
    )
    rows = load_1x2_matches(path, quarantine_path=quarantine)
    audit = __import__("json").loads(quarantine.read_text(encoding="utf-8"))
    assert len(rows) == 1
    assert rows[0]["home_team"] == "C"
    assert audit["quarantined_conflicting_fixtures"] == 1


def test_competition_without_enough_history_stays_blocked():
    result = train_1x2_models(historical_rows(80))
    assert result["competitions"]["Test League"]["eligible"] is False
    assert "needs at least 200 labelled matches" in result["competitions"]["Test League"]["reasons"]


def test_1x2_model_is_competition_scoped_and_returns_no_unvalidated_probability():
    rows = historical_rows(300)
    result = train_1x2_models(rows)
    assert result["status"] == "evaluated"
    assert "Test League" in result["competitions"]
    prediction = predict_1x2(result, "Unknown League", "Home A", "Away A")
    assert prediction["eligible"] is False
    assert "calibrated_probabilities" not in prediction



def test_loader_quarantines_unsettled_rows_and_keeps_only_observed_scores(tmp_path):
    path = tmp_path / "results.csv"
    quarantine = tmp_path / "unlabelled.json"
    path.write_text(
        "date,competition,home_team,away_team,home_goals,away_goals\n"
        "2025-01-01,League,A,B,1,0\n"
        "2025-01-08,League,C,D,,\n",
        encoding="utf-8",
    )
    rows = load_1x2_matches(path, quarantine_path=quarantine)
    assert len(rows) == 1
    audit = __import__("json").loads(quarantine.read_text(encoding="utf-8"))
    assert audit["quarantined_unlabelled_rows"] == 1
    assert audit["unlabelled_rows"][0]["reason"] == "Missing settled full-time score label."


def test_loader_requires_quarantine_path_when_unsettled_rows_exist(tmp_path):
    path = tmp_path / "results.csv"
    path.write_text(
        "date,competition,home_team,away_team,home_goals,away_goals\n"
        "2025-01-08,League,C,D,,\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="provide quarantine_path"):
        load_1x2_matches(path)

def test_same_competition_holdout_report_has_three_way_metrics():
    result = train_1x2_models(historical_rows(300))
    report = result["competitions"]["Test League"]
    if report["eligible"]:
        assert set(report["calibrated_holdout"]) >= {"log_loss", "brier_score", "top_label_ece_10_bins"}
        prediction = predict_1x2(result, "Test League", "Home A", "Away A")
        assert prediction["eligible"] is True
        assert sum(prediction["calibrated_probabilities"].values()) == pytest.approx(1.0)
    else:
        assert report["reasons"]

def test_prediction_rejects_stored_model_without_explicit_eligible_validation():
    artifact = {"models": {"Test League": {"validation": {"eligible": False}}}}
    result = predict_1x2(artifact, "Test League", "Home A", "Away A")
    assert result["eligible"] is False
    assert "calibrated_probabilities" not in result

def test_prediction_uses_only_explicit_reviewed_team_aliases():
    model = HistoricalTeamModel()
    start = datetime(2026, 1, 1)
    for index in range(12):
        model.update({
            "date": start + timedelta(days=index),
            "home_team": "Historical Home", "away_team": "Historical Away",
            "home_goals": 2, "away_goals": 0,
        })
    artifact = {"models": {"Test League": {
        "model": model.to_dict(), "temperature": 1.0,
        "latest_label_date": "2026-01-12",
        "validation": {"eligible": True},
        "model_version": "test",
    }}}
    aliases = {"Test League": {
        "ESPN Home": "Historical Home", "ESPN Away": "Historical Away",
    }}
    result = predict_1x2(
        artifact, "Test League", "ESPN Home", "ESPN Away",
        team_aliases=aliases,
    )
    assert result["eligible"] is True
    assert result["home_team_model_key"] == "Historical Home"
    assert result["away_team_model_key"] == "Historical Away"
    no_fuzzy = predict_1x2(
        artifact, "Test League", "Unlisted Home", "Unlisted Away",
        team_aliases=aliases,
    )
    assert no_fuzzy["eligible"] is False

def test_packaged_reviewed_team_aliases_resolve_to_real_model_teams():
    import json
    from pathlib import Path
    artifact = json.loads(Path("data/jackpot-1x2-model.json").read_text(encoding="utf-8"))
    alias_data = json.loads(Path("data/jackpot-team-aliases.json").read_text(encoding="utf-8"))
    aliases = alias_data["aliases"]
    assert sum(len(items) for items in aliases.values()) >= 40
    for competition, mapping in aliases.items():
        teams = artifact["models"][competition]["model"]["teams"]
        for source_name, model_name in mapping.items():
            assert model_name in teams, (competition, source_name, model_name)
