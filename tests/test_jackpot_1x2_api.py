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
    monkeypatch.setenv("JACKPOT_1X2_MODEL_PATH", str(artifact_path))
    kickoff = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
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
