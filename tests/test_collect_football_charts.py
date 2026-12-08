import csv
import io
import zipfile

from scripts.collect_football_charts import normalize_archive


def make_archive(rows):
    columns = [
        "league", "league_name", "country", "season", "match_date", "time",
        "kickoff_utc", "home_team", "away_team", "ht_result", "ft_result",
        "home_goals", "away_goals", "total_goals", "result", "first_goal_time",
        "all_goal_times",
    ]
    raw = io.StringIO()
    writer = csv.DictWriter(raw, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("football_charts_matches_v2026.10.csv", raw.getvalue())
    return data.getvalue()


def test_imports_only_mapped_leagues_and_observed_half_time_and_first5_labels():
    rows, report = normalize_archive(make_archive([
        {
            "league": "eng-premier-league", "league_name": "Premier League",
            "country": "England", "season": "2025-2026",
            "match_date": "2026-05-01", "kickoff_utc": "2026-05-01T15:00:00Z",
            "home_team": "Alpha", "away_team": "Beta", "ht_result": "1:0",
            "home_goals": "2", "away_goals": "1", "total_goals": "3",
            "all_goal_times": "3,47,90",
        },
        {
            "league": "eng-premier-league", "league_name": "Premier League",
            "country": "England", "season": "2025-2026",
            "match_date": "2026-05-02", "kickoff_utc": "2026-05-02T15:00:00Z",
            "home_team": "Gamma", "away_team": "Delta", "ht_result": "0:0",
            "home_goals": "0", "away_goals": "0", "total_goals": "0",
            "all_goal_times": "",
        },
        {
            "league": "esp-laliga", "league_name": "LaLiga", "country": "Spain",
            "season": "2025-2026", "match_date": "2026-05-03",
            "kickoff_utc": "2026-05-03T18:00:00Z", "home_team": "Epsilon",
            "away_team": "Zeta", "ht_result": "1:1", "home_goals": "2",
            "away_goals": "2", "total_goals": "4", "all_goal_times": "5,20,70,88",
        },
        {
            "league": "eng-premier-league", "league_name": "Premier League",
            "country": "England", "season": "2025-2026",
            "match_date": "2026-05-04", "kickoff_utc": "2026-05-04T15:00:00Z",
            "home_team": "Missing Times", "away_team": "Away",
            "ht_result": "0:0", "home_goals": "1", "away_goals": "0",
            "total_goals": "1", "all_goal_times": "",
        },
        {
            "league": "other", "league_name": "Unknown League",
            "country": "Nowhere", "season": "2025-2026",
            "match_date": "2026-05-05", "kickoff_utc": "2026-05-05T15:00:00Z",
            "home_team": "A", "away_team": "B", "ht_result": "1:0",
            "home_goals": "1", "away_goals": "0", "total_goals": "1",
            "all_goal_times": "4",
        },
    ]))
    assert len(rows) == 4
    assert rows[0]["competition"] == "ENG_1_premier-league"
    assert rows[0]["first5_goal"] == "1"
    assert rows[0]["half_time_home_goals"] == "1"
    assert rows[1]["first5_goal"] == "0"
    assert rows[2]["competition"] == "ESP_1_la-liga"
    assert rows[2]["first5_goal"] == "1"
    assert rows[3]["first5_goal"] == ""
    assert all(row["home_corners"] == row["home_cards"] == "" for row in rows)
    assert report["corners_and_cards_provided"] is False
    assert report["half_time_labels_by_competition"]["ENG_1_premier-league"] == 3
    assert report["first5_labels_by_competition"]["ENG_1_premier-league"] == 2


def test_utc_kickoff_date_is_used_for_chronological_ordering():
    rows, _ = normalize_archive(make_archive([{
        "league": "ita-serie-a", "league_name": "Serie A", "country": "Italy",
        "season": "2025-2026", "match_date": "2026-05-01",
        "kickoff_utc": "2026-05-01T00:30:00+02:00",
        "home_team": "Home", "away_team": "Away", "ht_result": "0:0",
        "home_goals": "0", "away_goals": "0", "total_goals": "0",
        "all_goal_times": "",
    }]))
    assert rows[0]["date"] == "2026-04-30"


def test_rejects_archive_without_documented_match_csv():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("wrong.csv", "date,home_team\n")
    try:
        normalize_archive(data.getvalue())
    except ValueError as exc:
        assert "Expected exactly one Football Charts matches CSV" in str(exc)
    else:
        raise AssertionError("Unexpected archive layout must fail closed")
