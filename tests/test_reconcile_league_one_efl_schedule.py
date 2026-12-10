import csv
from pathlib import Path

from scripts.reconcile_league_one_efl_schedule import reconcile


def _round_robin_24():
    teams = [f"Club {i:02d}" for i in range(24)]
    fixtures = []
    ring = teams[:]
    for round_no in range(23):
        for i in range(12):
            home, away = ring[i], ring[-1 - i]
            fixtures.append((home, away))
        ring = [ring[0], ring[-1], *ring[1:-1]]
    first_leg = fixtures[:]
    return first_leg + [(away, home) for home, away in first_leg]


def _write(path: Path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _datasets(tmp_path):
    fixtures = _round_robin_24()
    schedule = []
    results = []
    for i, (home, away) in enumerate(fixtures):
        day = 1 + i // 12
        month = 8 if day <= 31 else 9
        dom = day if day <= 31 else day - 31
        match_date = f"2025-{month:02d}-{dom:02d}"
        hg, ag = i % 4, (i * 3) % 3
        schedule.append({
            "official_fixture_id": f"EFL-{i+1:03d}", "date": match_date,
            "phase": "regular_season", "home_team": home, "away_team": away,
            "status": "finished", "home_goals": str(hg), "away_goals": str(ag),
            "source_url": "https://www.efl.com/match-centre/",
        })
        results.append({
            "date": match_date, "competition": "English League One 2025/26",
            "home_team": home, "away_team": away, "home_goals": str(hg),
            "away_goals": str(ag), "source_id": "openfootball/england", "source_license": "CC0-1.0",
        })
    schedule_path, results_path = tmp_path / "efl.csv", tmp_path / "results.csv"
    _write(schedule_path, schedule)
    _write(results_path, results)
    return schedule_path, results_path, schedule, results


def test_official_schedule_reconciles_552_regular_season_fixtures_and_excludes_playoffs(tmp_path):
    schedule_path, results_path, schedule, results = _datasets(tmp_path)
    schedule.append({
        "official_fixture_id": "EFL-PLAYOFF-1", "date": "2026-05-09",
        "phase": "play_off", "home_team": "Club 01", "away_team": "Club 02",
        "status": "finished", "home_goals": "1", "away_goals": "0",
        "source_url": "https://www.efl.com/match-centre/",
    })
    results.append({
        "date": "2026-05-09", "competition": "English League One 2025/26",
        "home_team": "Club 01", "away_team": "Club 02", "home_goals": "1",
        "away_goals": "0", "source_id": "openfootball/england", "source_license": "CC0-1.0",
    })
    _write(schedule_path, schedule)
    _write(results_path, results)
    report = reconcile(schedule_path, results_path)
    assert report["status"] == "verified"
    assert report["official_schedule_rows"] == 552
    assert report["reconciled_fixture_count"] == 552


def test_official_efl_score_resolves_source_score_conflict(tmp_path):
    schedule_path, results_path, _, results = _datasets(tmp_path)
    wrong = dict(results[0])
    wrong["home_goals"] = "9"
    wrong["source_id"] = "openfootball/football.json"
    results.append(wrong)
    _write(results_path, results)
    report = reconcile(schedule_path, results_path)
    assert report["status"] == "verified"
    assert report["source_score_conflict_count"] == 1
    assert report["reconciled_fixtures"][0]["home_goals"] == int(results[0]["home_goals"])


def test_missing_official_score_keeps_schedule_blocked(tmp_path):
    schedule_path, results_path, schedule, _ = _datasets(tmp_path)
    schedule[0]["home_goals"] = ""
    _write(schedule_path, schedule)
    report = reconcile(schedule_path, results_path)
    assert report["status"] == "blocked"
    assert report["missing_official_score_count"] == 1
    assert report["reconciled_fixture_count"] == 551


def test_official_fixture_date_is_used_to_normalize_source_date_variant(tmp_path):
    schedule_path, results_path, _, results = _datasets(tmp_path)
    results[0]["date"] = "2025-08-02"
    _write(results_path, results)
    report = reconcile(schedule_path, results_path)
    assert report["status"] == "blocked"
    assert report["date_mismatch_count"] == 1
    assert report["reconciled_fixture_count"] == 551
