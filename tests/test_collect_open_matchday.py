import csv
import io
import json
import sys
import urllib.error
import zipfile

from scripts import collect_open_matchday as collector


def make_archive():
    raw = io.StringIO()
    writer = csv.DictWriter(raw, fieldnames=[
        "date", "home", "away", "home_corners", "away_corners",
        "home_yellow", "home_red", "away_yellow", "away_red",
        "ht_home", "ht_away", "goal_minutes",
    ])
    writer.writeheader()
    writer.writerow({
        "date": "2026-12-01", "home": "Alpha", "away": "Beta",
        "home_corners": "5", "away_corners": "4",
        "home_yellow": "1", "home_red": "0",
        "away_yellow": "2", "away_red": "0",
        "ht_home": "1", "ht_away": "0", "goal_minutes": "3,74",
    })
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr(
            "open-matchday-master/data/eng_1_premier-league/results_2026.csv",
            raw.getvalue(),
        )
    return payload.getvalue()


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_rate_limited_commit_api_uses_pinned_audit_snapshot(monkeypatch, tmp_path):
    archive = make_archive()
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        if request.full_url == collector.API_URL:
            raise urllib.error.HTTPError(
                request.full_url, 403, "rate limit exceeded", {}, None
            )
        return Response(archive)

    monkeypatch.setattr(collector.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(sys, "argv", [
        "collect_open_matchday.py",
        "--output", str(tmp_path / "candidate.csv"),
        "--archive-output", str(tmp_path / "source.zip"),
        "--archive-commit-output", str(tmp_path / "source-commit.txt"),
        "--metadata-output", str(tmp_path / "source-metadata.json"),
    ])

    collector.main()

    assert calls == [
        collector.API_URL,
        collector.ARCHIVE_URL.format(collector.FALLBACK_SOURCE_COMMIT),
    ]
    metadata = json.loads((tmp_path / "source-metadata.json").read_text())
    assert metadata["source_commit"] == collector.FALLBACK_SOURCE_COMMIT
    assert metadata["resolution"] == "pinned_fallback_after_api_rate_limit"
    assert metadata["training_admitted"] is False
    assert (tmp_path / "source-commit.txt").read_text() == collector.FALLBACK_SOURCE_COMMIT
    with (tmp_path / "candidate.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert rows[0]["home_cards"] == "1"
    assert rows[0]["first5_goal"] == "1"
