import csv
import json
import zipfile
from datetime import date, timedelta
from pathlib import Path

from scripts.audit_la_liga_cards_candidates import audit_archive


def _row(day, home, away, source="fixturedl"):
    return {
        "date": day.isoformat(), "home": home, "away": away, "source": source,
        "home_yellow": "2", "away_yellow": "1", "home_red": "0", "away_red": "0",
    }


def test_la_liga_candidate_audit_counts_complete_labels_but_never_admits_unverified_rows(tmp_path):
    archive_path = tmp_path / "open-matchday.zip"
    fields = ["date", "home", "away", "source", "home_yellow", "away_yellow", "home_red", "away_red"]
    start = date(2025, 1, 1)
    rows = []
    for i in range(40):
        day = start + timedelta(days=i)
        rows.append(_row(day, f"Home{i}A", f"Away{i}A"))
        rows.append(_row(day, f"Home{i}B", f"Away{i}B"))
    rows.append({**_row(start + timedelta(days=41), "Future", "Fixture"), "date": "2026-01-01"})
    rows.append({**_row(start, "Missing", "Label"), "home_red": ""})

    with zipfile.ZipFile(archive_path, "w") as archive:
        import io
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
        archive.writestr("open-matchday-master/data/ESP_1_la-liga/results_2526.csv", stream.getvalue())

    training_output = tmp_path / "admitted-cards.csv"
    report = audit_archive(archive_path, as_of=date(2025, 3, 1), source_commit="a" * 40, training_output=training_output)
    assert report["source_commit_sha"] == "a" * 40
    assert report["open_matchday_rights_status"] == "blocked_field_level_provenance_unverified"
    assert len(report["source_registry_sha256"]) == 64
    season = report["seasons"]["2526"]
    assert season["complete_card_candidate_matches"] == 80
    assert season["train_matches"] == 48
    assert season["candidate_calibration_matches"] == 16
    assert season["candidate_test_matches"] == 16
    assert season["effective_calibration_matches"] == 0
    assert season["effective_test_matches"] == 0
    assert season["test_sample_gap"] == 50
    assert season["calibration_sample_gap"] == 30
    assert report["admitted_training_matches"] == 0
    with training_output.open(newline="", encoding="utf-8") as stream:
        assert list(csv.DictReader(stream)) == []
    assert report["admission_status"] == "blocked_unverified_field_level_source_and_upstream_rights"
    assert report["model_gates_changed"] is False


def test_la_liga_candidate_audit_keeps_provider_distribution_visible(tmp_path):
    archive_path = tmp_path / "open-matchday.zip"
    fields = ["date", "home", "away", "source", "home_yellow", "away_yellow", "home_red", "away_red"]
    start = date(2025, 1, 1)
    with zipfile.ZipFile(archive_path, "w") as archive:
        import io
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow(_row(start, "A", "B", "espn"))
        writer.writerow(_row(start + timedelta(days=1), "C", "D", "fixturedl"))
        archive.writestr("repo/data/ESP_1_la-liga/results_2526.csv", stream.getvalue())
    report = audit_archive(archive_path, as_of=date(2025, 3, 1))
    assert report["seasons"]["2526"]["row_provider_counts"] == {"espn": 1, "fixturedl": 1}
    assert report["seasons"]["2526"]["admitted_training_matches"] == 0



def test_la_liga_candidate_audit_rejects_unpinned_source_commit(tmp_path):
    import pytest

    archive_path = tmp_path / "empty.zip"
    with zipfile.ZipFile(archive_path, "w"):
        pass
    with pytest.raises(ValueError, match="full 40-character Git commit SHA"):
        audit_archive(archive_path, as_of=date(2025, 3, 1), source_commit="master")



def test_la_liga_cards_export_requires_verified_field_mapping_and_permission(tmp_path):
    archive_path = tmp_path / "open-matchday.zip"
    fields = ["date", "home", "away", "source", "home_yellow", "away_yellow", "home_red", "away_red"]
    with zipfile.ZipFile(archive_path, "w") as archive:
        import io
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow(_row(date(2025, 1, 1), "Home", "Away", "fixturedl"))
        archive.writestr("repo/data/ESP_1_la-liga/results_2526.csv", stream.getvalue())

    permission_url = "https://provider.example/permission/la-liga-cards"
    registry = {
        "registry_version": 1,
        "competition": "ESP_1_la-liga",
        "market": "cards_over_2_5",
        "row_provider_mappings": {
            "fixturedl": {
                "cards_source_id": "verified_cards_provider",
                "field_level_source_verified": True,
                "evidence_url": permission_url,
            }
        },
        "sources": [{
            "source_id": "verified_cards_provider",
            "source_url": "https://provider.example/cards",
            "license": "Written permission for private non-commercial ML training",
            "rights_status": "verified_written_permission",
            "machine_learning_training": True,
            "derived_model_deployment": True,
            "competition": "ESP_1_la-liga",
            "market": "cards_over_2_5",
            "card_definition": "yellow_plus_red",
            "permission_evidence_url": permission_url,
        }],
    }
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps(registry), encoding="utf-8")
    training_output = tmp_path / "admitted-cards.csv"
    report = audit_archive(
        archive_path, as_of=date(2025, 3, 1), registry_path=registry_path,
        training_output=training_output,
    )
    with training_output.open(newline="", encoding="utf-8") as stream:
        admitted = list(csv.DictReader(stream))
    assert report["admitted_training_matches"] == 1
    assert report["admission_status"] == "admitted_from_verified_source"
    assert admitted[0]["cards_source_id"] == "verified_cards_provider"
    assert admitted[0]["home_cards"] == "2"
    assert admitted[0]["away_cards"] == "1"
