import json
from datetime import datetime, timedelta, timezone

from app import app


def test_jackpot_status_fails_closed_without_model_artifact(tmp_path, monkeypatch):
    monkeypatch.setenv("JACKPOT_1X2_MODEL_PATH", str(tmp_path / "missing.json"))
    response = app.test_client().get("/api/jackpot-12/status")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["available"] is False
    assert payload["eligible_competitions"] == []


def test_jackpot_probability_requires_exact_fixture_identity():
    response = app.test_client().post("/api/jackpot-12/probability", json={
        "competition": "League A", "home_team": "Home", "away_team": "Away"
    })
    assert response.status_code == 400
    assert "event_id" in response.get_json()["error"]
    assert "kickoff" in response.get_json()["error"]


def test_jackpot_probability_does_not_claim_approval_without_validated_model(tmp_path, monkeypatch):
    artifact_path = tmp_path / "model.json"
    artifact_path.write_text(json.dumps({
        "models": {}, "competitions": {}, "eligible_competitions": []
    }), encoding="utf-8")
    feed_path = tmp_path / "predictions.json"
    kickoff = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    feed_path.write_text(json.dumps({
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "source_error": None,
        "fixtures": [{
            "event_id": "test-event-123", "home": "Home", "away": "Away",
            "league": "Unvalidated League", "kickoff": kickoff,
            "status": "STATUS_SCHEDULED", "source": "ESPN test fixture"
        }]
    }), encoding="utf-8")
    monkeypatch.setenv("JACKPOT_1X2_MODEL_PATH", str(artifact_path))
    monkeypatch.setenv("PREDICTION_FEED_PATH", str(feed_path))
    response = app.test_client().post("/api/jackpot-12/probability", json={
        "event_id": "test-event-123", "kickoff": kickoff,
        "competition": "Unvalidated League", "home_team": "Home", "away_team": "Away"
    })
    assert response.status_code == 409
    payload = response.get_json()
    assert payload["eligible"] is False
    assert "reason" in payload
    assert "calibrated_probabilities" not in payload


def test_jackpot_probability_rejects_timezone_naive_kickoff(tmp_path, monkeypatch):
    artifact_path = tmp_path / "model.json"
    artifact_path.write_text(json.dumps({
        "models": {}, "competitions": {}, "eligible_competitions": []
    }), encoding="utf-8")
    monkeypatch.setenv("JACKPOT_1X2_MODEL_PATH", str(artifact_path))
    response = app.test_client().post("/api/jackpot-12/probability", json={
        "event_id": "test-event-123", "kickoff": "2027-01-01T12:00:00",
        "competition": "League", "home_team": "Home", "away_team": "Away"
    })
    assert response.status_code == 400
    assert "timezone offset" in response.get_json()["error"]

def test_jackpot_probability_rejects_event_not_in_fresh_discovery_feed(tmp_path, monkeypatch):
    feed_path = tmp_path / "predictions.json"
    kickoff = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    feed_path.write_text(json.dumps({
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "source_error": None,
        "fixtures": [{
            "event_id": "known-event", "home": "Home", "away": "Away",
            "league": "League", "kickoff": kickoff, "status": "STATUS_SCHEDULED"
        }]
    }), encoding="utf-8")
    monkeypatch.setenv("PREDICTION_FEED_PATH", str(feed_path))
    response = app.test_client().post("/api/jackpot-12/probability", json={
        "event_id": "invented-event", "kickoff": kickoff,
        "competition": "League", "home_team": "Home", "away_team": "Away"
    })
    assert response.status_code == 409
    assert "does not match a fixture" in response.get_json()["reason"]


def test_jackpot_probability_rejects_stale_discovery_feed(tmp_path, monkeypatch):
    feed_path = tmp_path / "predictions.json"
    kickoff = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    feed_path.write_text(json.dumps({
        "captured_at": (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
        "source_error": None,
        "fixtures": [{
            "event_id": "test-event", "home": "Home", "away": "Away",
            "league": "League", "kickoff": kickoff, "status": "STATUS_SCHEDULED"
        }]
    }), encoding="utf-8")
    monkeypatch.setenv("PREDICTION_FEED_PATH", str(feed_path))
    response = app.test_client().post("/api/jackpot-12/probability", json={
        "event_id": "test-event", "kickoff": kickoff,
        "competition": "League", "home_team": "Home", "away_team": "Away"
    })
    assert response.status_code == 409
    assert "feed is stale" in response.get_json()["reason"]

def test_packaged_jackpot_model_contains_real_validated_competition_artifacts(monkeypatch):
    monkeypatch.delenv("JACKPOT_1X2_MODEL_PATH", raising=False)
    response = app.test_client().get("/api/jackpot-12/status")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["available"] is True
    assert payload["eligible_competition_count"] >= 1
    assert payload["eligible_competitions"]
    assert payload["eligible_competition_count"] == len(payload["eligible_competitions"])

def test_final_approval_api_fails_closed_without_report(tmp_path, monkeypatch):
    monkeypatch.setenv("JACKPOT_12_APPROVAL_REPORT_PATH", str(tmp_path / "missing.json"))
    response = app.test_client().get("/api/jackpot-12/approved")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["available"] is False
    assert payload["approved_count"] == 0
    assert payload["jackpot_12_line"] == []


def test_final_approval_api_rejects_stale_report(tmp_path, monkeypatch):
    report_path = tmp_path / "approval.json"
    report_path.write_text(json.dumps({
        "generated_at": (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat(),
        "approved_selections": [{"approved": True}], "jackpot_12_line": [{"approved": True}],
        "jackpot_12_ready": True,
    }), encoding="utf-8")
    monkeypatch.setenv("JACKPOT_12_APPROVAL_REPORT_PATH", str(report_path))
    response = app.test_client().get("/api/jackpot-12/approved")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["available"] is False
    assert payload["approved_count"] == 0
    assert payload["jackpot_12_ready"] is False


def test_final_approval_api_exposes_exactly_twelve_fresh_approved_selections(tmp_path, monkeypatch):
    report_path = tmp_path / "approval.json"
    selections = [{"approved": True, "fixture_event_id": f"event-{i}", "home_team": f"Home {i}", "price_age_seconds": 60} for i in range(12)]
    report_path.write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "approved_selections_available",
        "approved_selections": selections, "jackpot_12_line": selections,
        "jackpot_12_ready": True, "wager_placed": False,
        "fixture_feed_age_seconds": 60,
    }), encoding="utf-8")
    monkeypatch.setenv("JACKPOT_12_APPROVAL_REPORT_PATH", str(report_path))
    response = app.test_client().get("/api/jackpot-12/approved")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["available"] is True
    assert payload["approved_count"] == 12
    assert len(payload["jackpot_12_line"]) == 12
    assert payload["wager_placed"] is False
    assert payload["booking_code_created"] is False

def test_final_approval_api_rechecks_price_age_at_display_time(tmp_path, monkeypatch):
    report_path = tmp_path / "approval.json"
    selections = [{"approved": True, "price_age_seconds": 10 * 60}]
    report_path.write_text(json.dumps({
        "generated_at": (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),
        "approved_selections": selections, "jackpot_12_line": [],
        "jackpot_12_ready": False, "fixture_feed_age_seconds": 60,
    }), encoding="utf-8")
    monkeypatch.setenv("JACKPOT_12_APPROVAL_REPORT_PATH", str(report_path))
    response = app.test_client().get("/api/jackpot-12/approved")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["available"] is False
    assert payload["approved_count"] == 0
    assert "15 minutes" in payload["message"]

def test_jackpot_status_reports_reviewed_alias_expanded_fixture_coverage():
    response = app.test_client().get("/api/jackpot-12/status")
    assert response.status_code == 200
    payload = response.get_json()
    coverage = payload["fixture_coverage"]
    assert coverage["available"] is True
    assert coverage["team_alias_count"] >= 40
    assert coverage["validated_competition_fixture_count"] >= 100
    assert coverage["team_history_ready_count"] >= 100
