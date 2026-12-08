import json
from pathlib import Path

from scripts.import_openfootball_cc0 import FIELDS, import_tree, parse_dataset


def test_imports_only_observed_full_time_and_half_time_scores(tmp_path: Path):
    data = {
        "name": "Premier League 2025/26",
        "matches": [
            {"date": "2025-08-01", "team1": "Alpha", "team2": "Beta",
             "score": {"ft": [2, 1], "ht": [1, 0]}},
            {"date": "2025-08-08", "team1": "Gamma", "team2": "Delta",
             "score": {"ft": [0, 0]}},
        ],
    }
    path = tmp_path / "league.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    rows = parse_dataset(path)
    assert len(rows) == 2
    assert rows[0]["home_goals"] == 2
    assert rows[0]["half_time_home_goals"] == 1
    assert rows[1]["half_time_home_goals"] == ""
    assert rows[0]["home_corners"] == ""
    assert rows[0]["home_cards"] == ""
    assert rows[0]["first5_goal"] == ""
    assert rows[0]["source_license"] == "CC0-1.0"


def test_import_tree_reports_competition_and_market_coverage(tmp_path: Path):
    (tmp_path / "2025-26").mkdir()
    payload = {"name": "Serie A", "matches": [
        {"date": "2025-08-01", "team1": "A", "team2": "B",
         "score": {"ft": [1, 0], "ht": [0, 0]}}
    ]}
    (tmp_path / "2025-26" / "it.1.json").write_text(json.dumps(payload))
    rows, coverage = import_tree(tmp_path)
    assert len(rows) == 1
    assert coverage["competitions"] == ["Serie A"]
    assert coverage["labels"]["home_goals"] == 1
    assert coverage["labels"]["half_time_home_goals"] == 1
    assert coverage["labels"]["home_corners"] == 0
    assert coverage["labels"]["home_cards"] == 0
    assert "never" not in coverage["important_limit"].lower()


def test_duplicate_fixture_rows_are_not_double_counted(tmp_path: Path):
    payload = {"name": "Cup", "matches": [
        {"date": "2025-08-01", "team1": "A", "team2": "B", "score": {"ft": [1, 0]}},
        {"date": "2025-08-01", "team1": "a", "team2": "b", "score": {"ft": [1, 0]}}
    ]}
    (tmp_path / "cup.json").write_text(json.dumps(payload))
    rows, coverage = import_tree(tmp_path)
    assert len(rows) == 1
    assert coverage["duplicate_rows_skipped"] == 1


def test_non_json_and_invalid_json_files_are_reported_not_silently_ingested(tmp_path: Path):
    (tmp_path / "bad.json").write_text("{broken")
    rows, coverage = import_tree(tmp_path)
    assert rows == []
    assert len(coverage["files_rejected"]) == 1


def test_parses_openfootball_world_football_txt_with_explicit_year_and_ht(tmp_path: Path):
    from scripts.import_openfootball_cc0 import parse_football_txt

    source = tmp_path / "2024-25_ng1.txt"
    source.write_text(
        "= Nigeria Professional League 2024/2025\n"
        "# Date Mon Jan 08 2024 - Tue Dec 31 2024 (358d)\n"
        "# Teams 2\n"
        "# Matches 2\n"
        "» Matchday 1\n"
        "08.09.\n"
        " 16:00 Abia Warriors FC v Remo Stars FC 0-2 (0-0)\n"
        "09.09.\n"
        " 16:00 Lobi Stars FC v Akwa United FC\n",
        encoding="utf-8",
    )
    rows = parse_football_txt(source)
    assert len(rows) == 2
    assert rows[0]["date"] == "2024-09-08"
    assert rows[0]["competition"] == "Nigeria Professional League 2024/2025"
    assert rows[0]["home_goals"] == 0
    assert rows[0]["away_goals"] == 2
    assert rows[0]["half_time_home_goals"] == 0
    assert rows[0]["half_time_away_goals"] == 0
    assert rows[1]["home_goals"] == ""
    assert rows[1]["home_corners"] == ""
    assert rows[0]["source_license"] == "CC0-1.0"


def test_football_txt_without_explicit_date_range_is_rejected(tmp_path: Path):
    from scripts.import_openfootball_cc0 import parse_football_txt
    source = tmp_path / "ambiguous.txt"
    source.write_text("= Unknown League\n08.09.\nA v B 1-0\n", encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="Date range header"):
        parse_football_txt(source)
