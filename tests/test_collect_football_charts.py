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


def test_expands_to_country_scoped_non_top_flight_leagues():
    rows, report = normalize_archive(make_archive([{
        "league": "algir1", "league_name": "Ligue 1", "country": "Algeria",
        "season": "2025-2026", "match_date": "2026-04-01",
        "kickoff_utc": "2026-04-01T15:00:00Z", "home_team": "Alger",
        "away_team": "Setif", "ht_result": "0:0", "home_goals": "1",
        "away_goals": "0", "total_goals": "1", "all_goal_times": "70",
    }]))
    assert len(rows) == 1
    assert rows[0]["competition"] == "ALG_ligue-1"
    assert report["competitions"]["ALG_ligue-1"] == 1
    assert report["half_time_labels_by_competition"]["ALG_ligue-1"] == 1


def test_country_scoped_league_slug_normalizes_accents():
    rows, _ = normalize_archive(make_archive([{
        "league": "bra-serie-a", "league_name": "Brasileiro Série A", "country": "Brazil",
        "season": "2025", "match_date": "2025-05-01",
        "kickoff_utc": "2025-05-01T15:00:00Z", "home_team": "Home",
        "away_team": "Away", "ht_result": "0:0", "home_goals": "1",
        "away_goals": "0", "total_goals": "1", "all_goal_times": "70",
    }]))
    assert rows[0]["competition"] == "BRA_1_serie-a"


def test_new_country_scoped_league_names_are_not_dropped():
    rows, _ = normalize_archive(make_archive([{
        "league": "albania-super-league", "league_name": "Super League", "country": "Albania",
        "season": "2024", "match_date": "2024-05-01",
        "kickoff_utc": "2024-05-01T15:00:00Z", "home_team": "Home",
        "away_team": "Away", "ht_result": "0:0", "home_goals": "1",
        "away_goals": "0", "total_goals": "1", "all_goal_times": "70",
    }]))
    assert rows[0]["competition"] == "ALB_super-league"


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



def test_download_archive_falls_back_to_publisher_mirror_and_fails_closed(monkeypatch):
    import json
    import pytest
    from scripts import collect_football_charts as collector

    data = make_archive([{
        "league": "eng-premier-league", "league_name": "Premier League",
        "country": "England", "match_date": "2026-05-01",
        "kickoff_utc": "2026-05-01T15:00:00Z", "home_team": "Alpha",
        "away_team": "Beta", "ht_result": "1:0", "home_goals": "1",
        "away_goals": "0", "total_goals": "1", "all_goal_times": "3",
    }])

    class Response:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return self.payload

    calls = []
    def fake_urlopen(request, timeout):
        url = request.full_url
        calls.append(url)
        if "api/records" in url:
            return Response(json.dumps({
                "metadata": {"license": {"id": "cc-by-4.0"}},
                "files": [],
            }).encode())
        return Response(data)

    monkeypatch.setattr(collector.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(ValueError, match="CSV SHA-256 mismatch"):
        collector.download_archive()
    assert calls[0] == collector.RECORD_URL
    assert calls[1].endswith("football_charts_matches_v2026.10.zip")


def test_download_archive_records_verified_publisher_mirror(monkeypatch):
    import json
    from scripts import collect_football_charts as collector

    data = make_archive([{
        "league": "eng-premier-league", "league_name": "Premier League",
        "country": "England", "match_date": "2026-05-01",
        "kickoff_utc": "2026-05-01T15:00:00Z", "home_team": "Alpha",
        "away_team": "Beta", "ht_result": "1:0", "home_goals": "1",
        "away_goals": "0", "total_goals": "1", "all_goal_times": "3",
    }])

    class Response:
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return self.payload

    def fake_urlopen(request, timeout):
        if "api/records" in request.full_url:
            return Response(json.dumps({
                "metadata": {"license": {"id": "cc-by-4.0"}},
                "files": [],
            }).encode())
        return Response(data)

    class Digest:
        def hexdigest(self):
            return "08d1a0863d703550fe6e7fb1ef9faed4ea3cea95c664012373b1a1e1f159be10"

    monkeypatch.setattr(collector.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(collector.hashlib, "sha256", lambda payload: Digest())
    archive, source = collector.download_archive()
    assert archive == data
    assert source["download_source"] == "publisher mirror"
    assert source["license"] == "CC BY 4.0"
    assert source["csv_sha256"] == Digest().hexdigest()
