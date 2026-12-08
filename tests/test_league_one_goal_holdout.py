import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from scripts.audit_league_one_goal_holdout import audit


def _write_dataset(path: Path, include_out_of_season=True):
    fields = [
        "date", "competition", "home_team", "away_team", "home_goals",
        "away_goals", "source_id", "source_license",
    ]
    rows = []
    start = date(2024, 8, 1)
    for i in range(220):
        d = start + timedelta(days=i)
        rows.append({
            "date": d.isoformat(), "competition": "English League One 2024/25",
            "home_team": "Alpha" if i % 2 == 0 else "Beta",
            "away_team": "Beta" if i % 2 == 0 else "Alpha",
            "home_goals": str(i % 4), "away_goals": str((i * 3) % 3),
            "source_id": "openfootball/football.json", "source_license": "CC0-1.0",
        })
    start = date(2025, 8, 1)
    for i in range(60):
        d = start + timedelta(days=i * 3)
        rows.append({
            "date": d.isoformat(), "competition": "English League One 2025/26",
            "home_team": "Alpha" if i % 2 == 0 else "Beta",
            "away_team": "Beta" if i % 2 == 0 else "Alpha",
            "home_goals": str((i * 7) % 4), "away_goals": str((i * 5) % 3),
            "source_id": "openfootball/england", "source_license": "CC0-1.0",
        })
    if include_out_of_season:
        rows.append({
            "date": "2026-08-15", "competition": "English League One 2025/26",
            "home_team": "Gamma", "away_team": "Delta", "home_goals": "1",
            "away_goals": "0", "source_id": "openfootball/england", "source_license": "CC0-1.0",
        })
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def test_league_one_audit_excludes_next_season_dates_and_blocks_incomplete_latest_season(tmp_path):
    source = tmp_path / "league-one.csv"
    _write_dataset(source)
    report = audit(source, today=date(2026, 12, 8))
    assert report["valid_labelled_matches"] == 280
    assert report["rejections"]["out_of_season_row"] == 1
    assert report["chronological_sample"]["calibration"] >= 30
    assert report["chronological_sample"]["test"] >= 50
    assert report["latest_season"] == "English League One 2025/26"
    assert report["latest_season_complete"] is False
    assert report["schedule_reconciliation_status"] == "blocked_no_independent_authoritative_fixture_schedule"
    assert report["latest_season_source_fixture_pair_counts"]["openfootball/england"] == 2
    assert report["latest_season_cross_source_fixture_identity_count"] == 60
    assert report["final_test_is_frozen"] is True
    assert "no final-test outcomes used" in report["validation_method"]
    assert report["status"] == "blocked"
    assert report["schedule_reconciliation_status"] == "blocked_no_independent_authoritative_fixture_schedule"


def test_league_one_audit_rejects_conflicting_duplicate_scores(tmp_path):
    source = tmp_path / "league-one-conflict.csv"
    _write_dataset(source, include_out_of_season=False)
    rows = list(csv.DictReader(source.open()))
    duplicate = dict(rows[0])
    duplicate["home_goals"] = "4"
    rows.append(duplicate)
    with source.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report = audit(source, today=date(2026, 12, 8))
    assert report["rejections"]["conflicting_fixture_quarantined"] == 1
    conflict = report["quarantined_conflicts"][0]
    assert conflict["date"] == "2024-08-01"
    assert conflict["resolution"].startswith("quarantined;")
    assert report["status"] == "blocked"
