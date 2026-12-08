import csv
import json

from scripts.quarantine_unverified_la_liga_cards import quarantine


def test_quarantine_removes_only_unverified_la_liga_card_labels(tmp_path):
    source = tmp_path / "input.csv"
    output = tmp_path / "training.csv"
    report_path = tmp_path / "report.json"
    fields = ["date", "competition", "home_team", "away_team", "home_cards", "away_cards", "home_corners"]
    with source.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "date": "2026-12-01", "competition": "ESP_1_la-liga",
            "home_team": "A", "away_team": "B", "home_cards": "3",
            "away_cards": "2", "home_corners": "7",
        })
        writer.writerow({
            "date": "2026-12-02", "competition": "ENG_1_premier-league",
            "home_team": "C", "away_team": "D", "home_cards": "1",
            "away_cards": "2", "home_corners": "5",
        })
        writer.writerow({
            "date": "2026-12-03", "competition": "ESP_1_la-liga",
            "home_team": "E", "away_team": "F", "home_cards": "",
            "away_cards": "1", "home_corners": "4",
        })

    report = quarantine(source, output, report_path)
    with output.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["home_cards"] == rows[0]["away_cards"] == ""
    assert rows[0]["home_corners"] == "7"
    assert rows[1]["home_cards"] == "1" and rows[1]["away_cards"] == "2"
    assert rows[2]["home_cards"] == rows[2]["away_cards"] == ""
    assert report["input_rows"] == 3
    assert report["quarantined_la_liga_card_rows"] == 2
    assert report["quarantined_partial_card_rows"] == 1
    assert report["admitted_la_liga_card_rows"] == 0
    assert json.loads(report_path.read_text())["model_approval_gates_changed"] is False


def test_quarantine_requires_card_columns(tmp_path):
    import pytest

    source = tmp_path / "input.csv"
    source.write_text("date,competition,home_team,away_team\n2026-12-01,ESP_1_la-liga,A,B\n")
    with pytest.raises(ValueError, match="missing required fields"):
        quarantine(source, tmp_path / "out.csv", tmp_path / "report.json")
