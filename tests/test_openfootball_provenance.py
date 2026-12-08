import csv
import hashlib
import json
from pathlib import Path
import pytest

from scripts.stamp_openfootball_provenance import stamp

def test_stamps_each_fixture_with_immutable_source_provenance(tmp_path: Path):
    registry = {"sources": {"openfootball/england": {
        "repository": "https://github.com/openfootball/england",
        "license": "CC0-1.0"
    }}}
    archive = tmp_path / "snapshot.zip"
    archive.write_bytes(b"immutable snapshot")
    provenance = {"openfootball/england": {
        "repository": "https://github.com/openfootball/england",
        "license": "CC0-1.0",
        "commit_sha": "a" * 40,
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "archive_path": str(archive)
    }}
    (tmp_path / "registry.json").write_text(json.dumps(registry))
    (tmp_path / "provenance.json").write_text(json.dumps(provenance))
    source = tmp_path / "in.csv"
    with source.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["date","competition","home_team","away_team","home_goals","away_goals","home_corners","away_corners","home_cards","away_cards","first5_goal","source_id","source_url","source_license","source_file","source_match_id"])
        writer.writeheader()
        writer.writerow({"date":"2025-08-01","competition":"English League One 2025/26","home_team":"A","away_team":"B","home_goals":"1","away_goals":"0","source_id":"openfootball/england","source_url":"https://github.com/openfootball/england","source_license":"CC0-1.0","source_file":"england/2025-26/3-league1.txt","source_match_id":"3-league1.txt:12"})
    output = tmp_path / "out.csv"
    report = stamp(source, output, tmp_path / "provenance.json", tmp_path / "registry.json")
    with output.open(newline="") as f:
        row = next(csv.DictReader(f))
    assert report["status"] == "passed"
    assert row["source_commit_sha"] == "a" * 40
    assert row["source_archive_sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()

def test_rejects_missing_or_invalid_snapshot_pin(tmp_path: Path):
    registry = {"sources": {"openfootball/england": {"repository":"https://github.com/openfootball/england","license":"CC0-1.0"}}}
    provenance = {"openfootball/england": {"repository":"https://github.com/openfootball/england","license":"CC0-1.0","commit_sha":"master","archive_sha256":"bad"}}
    for name, data in (("registry.json", registry), ("provenance.json", provenance)):
        (tmp_path / name).write_text(json.dumps(data))
    source = tmp_path / "in.csv"
    source.write_text("source_id\n")
    with pytest.raises(ValueError, match="Invalid pinned commit"):
        stamp(source, tmp_path / "out.csv", tmp_path / "provenance.json", tmp_path / "registry.json")

def test_rejects_event_market_labels_in_goal_only_pipeline(tmp_path: Path):
    registry = {"sources": {"openfootball/england": {"repository":"https://github.com/openfootball/england","license":"CC0-1.0"}}}
    archive = tmp_path / "snapshot.zip"
    archive.write_bytes(b"immutable snapshot")
    provenance = {"openfootball/england": {"repository":"https://github.com/openfootball/england","license":"CC0-1.0","commit_sha":"a"*40,"archive_sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),"archive_path":str(archive)}}
    (tmp_path / "registry.json").write_text(json.dumps(registry))
    (tmp_path / "provenance.json").write_text(json.dumps(provenance))
    source = tmp_path / "in.csv"
    source.write_text("date,source_id,source_url,source_license,source_file,source_match_id,home_corners\n2025-08-01,openfootball/england,https://github.com/openfootball/england,CC0-1.0,england.txt,england.txt:1,4\n")
    with pytest.raises(ValueError, match="Disallowed event label"):
        stamp(source, tmp_path / "out.csv", tmp_path / "provenance.json", tmp_path / "registry.json")



def test_quarantines_future_dated_fixture_rows_before_training(tmp_path: Path):
    from datetime import date

    registry = {"sources": {"openfootball/england": {
        "repository": "https://github.com/openfootball/england",
        "license": "CC0-1.0"
    }}}
    archive = tmp_path / "snapshot.zip"
    archive.write_bytes(b"immutable snapshot")
    provenance = {"openfootball/england": {
        "repository": "https://github.com/openfootball/england",
        "license": "CC0-1.0",
        "commit_sha": "b" * 40,
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "archive_path": str(archive)
    }}
    (tmp_path / "registry.json").write_text(json.dumps(registry))
    (tmp_path / "provenance.json").write_text(json.dumps(provenance))
    source = tmp_path / "in.csv"
    fields = ["date", "competition", "home_team", "away_team", "home_goals", "away_goals",
              "source_id", "source_url", "source_license", "source_file", "source_match_id"]
    with source.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for match_date, match_id in (("2026-12-07", "played"), ("2026-12-09", "future")):
            writer.writerow({
                "date": match_date, "competition": "League One", "home_team": "A",
                "away_team": "B", "home_goals": "1", "away_goals": "0",
                "source_id": "openfootball/england",
                "source_url": "https://github.com/openfootball/england",
                "source_license": "CC0-1.0", "source_file": "england.txt",
                "source_match_id": match_id
            })
    output = tmp_path / "eligible.csv"
    report = stamp(source, output, tmp_path / "provenance.json", tmp_path / "registry.json",
                   as_of_date=date(2026, 12, 8))
    with output.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert rows[0]["source_match_id"] == "played"
    assert report["rows"] == 1
    assert report["as_of_date_utc"] == "2026-12-08"
    assert report["future_rows_quarantined"] == 1
    assert report["future_row_examples"][0]["source_match_id"] == "future"
