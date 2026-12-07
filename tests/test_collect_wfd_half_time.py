import csv
import io
import zipfile

from scripts.collect_wfd_half_time import FIELDS, normalize_archive


def make_archive(rows):
    raw = io.StringIO()
    columns = [
        "date", "competition_name", "home_team", "away_team",
        "home_goals", "away_goals", "ht_home_goals", "ht_away_goals",
    ]
    writer = csv.DictWriter(raw, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("wfd/data/matches.csv", raw.getvalue())
    return data.getvalue()


def test_wfd_collector_keeps_only_mapped_competitions_and_observed_halftime():
    archive = make_archive([
        {"date": "2026-05-01", "competition_name": "English Premier League",
         "home_team": "Alpha", "away_team": "Beta", "home_goals": 2,
         "away_goals": 1, "ht_home_goals": 1, "ht_away_goals": 0},
        {"date": "2026-05-02", "competition_name": "English Premier League",
         "home_team": "Gamma", "away_team": "Delta", "home_goals": 2,
         "away_goals": 1, "ht_home_goals": "", "ht_away_goals": ""},
        {"date": "2026-05-03", "competition_name": "Unknown League",
         "home_team": "A", "away_team": "B", "home_goals": 1,
         "away_goals": 0, "ht_home_goals": 1, "ht_away_goals": 0},
        {"date": "2015-02-29", "competition_name": "English Premier League",
         "home_team": "Invalid Date FC", "away_team": "Away FC", "home_goals": 1,
         "away_goals": 0, "ht_home_goals": 1, "ht_away_goals": 0},
    ])
    rows = normalize_archive(archive)
    assert len(rows) == 1
    assert rows[0]["competition"] == "ENG_1_premier-league"
    assert rows[0]["half_time_home_goals"] == "1"
    assert rows[0]["half_time_away_goals"] == "0"
    assert rows[0]["home_corners"] == ""
    assert rows[0]["first5_goal"] == ""


def test_wfd_collector_rejects_unexpected_archive_layout():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("wrong/path.csv", "date\n")
    try:
        normalize_archive(data.getvalue())
    except ValueError as exc:
        assert "Expected exactly one data/matches.csv" in str(exc)
    else:
        raise AssertionError("Unexpected archive layout must fail closed")
