import json
from pathlib import Path
from unittest.mock import patch

from predictivewinning import audit


class FakeResponse:
    def __init__(self, payload=b""):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


def test_local_file_fallback_records_and_reads(tmp_path, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    path = tmp_path / "audit" / "predictions.jsonl"

    saved = audit.record_prediction({"home_team": "A", "away_team": "B"}, path)
    loaded = audit.read_predictions(path)

    assert saved["status"] == "PENDING"
    assert loaded == [saved]
    assert audit.audit_storage_mode() == "local_file"


def test_supabase_record_posts_private_payload(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-secret")
    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["method"] = request.method
        seen["headers"] = dict(request.header_items())
        seen["body"] = json.loads(request.data.decode("utf-8"))
        seen["timeout"] = timeout
        return FakeResponse()

    with patch("predictivewinning.audit.urlopen", fake_urlopen):
        saved = audit.record_prediction({"home_team": "A", "away_team": "B"})

    assert seen["url"] == "https://example.supabase.co/rest/v1/pw_prediction_audit"
    assert seen["method"] == "POST"
    assert seen["body"]["payload"] == saved
    assert seen["timeout"] == 8
    assert audit.audit_storage_mode() == "supabase"


def test_supabase_history_reads_payload_rows(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co/")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-secret")
    expected = [{"home_team": "A", "away_team": "B"}]

    def fake_urlopen(request, timeout):
        assert request.method == "GET"
        assert "status=eq.PENDING" in request.full_url
        assert "order=recorded_at.desc" in request.full_url
        return FakeResponse(json.dumps([{"payload": expected[0]}]).encode("utf-8"))

    with patch("predictivewinning.audit.urlopen", fake_urlopen):
        assert audit.read_predictions() == expected


def test_partial_supabase_configuration_is_rejected(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)

    try:
        audit.audit_storage_mode()
    except audit.AuditStoreError as exc:
        assert "Configure both" in str(exc)
    else:
        raise AssertionError("partial configuration should fail")


def test_invalid_supabase_url_fails_with_actionable_error(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-secret")

    try:
        audit.audit_storage_mode()
    except audit.AuditStoreError as exc:
        assert "HTTPS project URL" in str(exc)
    else:
        raise AssertionError("malformed Supabase URL should fail clearly")
