import csv
from pathlib import Path

from scripts.audit_openfootball_coverage import audit


def test_coverage_audit_counts_only_observed_market_labels(tmp_path: Path):
    source = tmp_path / "data.csv"
    fields = [
        "date", "competition", "home_team", "away_team", "home_goals", "away_goals",
        "half_time_home_goals", "half_time_away_goals", "home_corners", "away_corners",
        "home_cards", "away_cards",
    ]
    rows = [
        {"date":"2024-01-01","competition":"Nigeria Professional League","home_team":"A","away_team":"B",
         "home_goals":"1","away_goals":"0","half_time_home_goals":"0","half_time_away_goals":"0"},
        {"date":"2024-01-02","competition":"Nigeria Professional League","home_team":"C","away_team":"D",
         "home_goals":"2","away_goals":"1"},
    ]
    with source.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    report=audit(source)
    comp=report["competitions"]["Nigeria Professional League"]
    assert comp["fixtures"] == 2
    assert comp["full_time_goals"] == 2
    assert comp["first_half_goals"] == 1
    assert comp["corners"] == 0
    assert comp["cards"] == 0
