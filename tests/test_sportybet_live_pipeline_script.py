import json
import sys

from scripts import sportybet_live_pipeline as pipeline


def test_upstream_rejection_writes_explicit_empty_snapshot(monkeypatch, tmp_path):
    class RejectedClient:
        def get_fixtures(self, timeline_hours=720, max_pages=100, page_size=100):
            raise pipeline.SportyBetError("UPSTREAM_REJECTED", "provider rejected request")

    output = tmp_path / "snapshot.json"
    monkeypatch.setattr(pipeline, "SportyBetClient", RejectedClient)
    monkeypatch.setattr(pipeline, "fetch_fixtures", lambda: (_ for _ in ()).throw(RuntimeError("fallback offline")))
    monkeypatch.setattr(sys, "argv", ["sportybet_live_pipeline.py", "--output", str(output)])

    pipeline.main()

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["fixture_count"] == 0
    assert payload["fixtures"] == []
    assert payload["feed_error"]["code"] == "UPSTREAM_REJECTED"


def test_fixture_window_and_page_limit_are_passed_to_public_feed(monkeypatch, tmp_path):
    calls = {}
    class CapturingClient:
        def __init__(self): pass
        def get_fixtures(self, timeline_hours=720, max_pages=100, page_size=100):
            calls["timeline_hours"] = timeline_hours
            calls["max_pages"] = max_pages
            calls["page_size"] = page_size
            return {"captured_at": "2026-12-07T00:00:00+00:00", "fixture_count": 0, "fixtures": []}
    output = tmp_path / "snapshot.json"
    monkeypatch.setattr(pipeline, "SportyBetClient", CapturingClient)
    monkeypatch.setattr(sys, "argv", [
        "sportybet_live_pipeline.py", "--output", str(output), "--hours", "168", "--pages", "100"
    ])
    pipeline.main()
    assert calls == {"timeline_hours": 168, "max_pages": 100, "page_size": 50}
    assert json.loads(output.read_text(encoding="utf-8"))["fixture_count"] == 0



def test_upstream_rejection_uses_fixture_only_fallback_without_odds(monkeypatch, tmp_path):
    class RejectedClient:
        def get_fixtures(self, timeline_hours=720, max_pages=100, page_size=100):
            raise pipeline.SportyBetError(
                "UPSTREAM_REJECTED", "provider rejected request",
                upstream_code="19411", upstream_message="request rejected",
                request_path="/factsCenter/pcUpcomingEvents",
            )

    fallback = {
        "source": "open-matchday (fixture-only)",
        "captured_at": "2026-12-07T00:00:00+00:00",
        "fixtures": [{"event_id": "research-only", "markets": [], "odds_available": False}],
        "fixture_count": 1,
        "fallback_mode": "fixture_only_no_odds_or_market_ids",
    }
    output = tmp_path / "fallback.json"
    monkeypatch.setattr(pipeline, "SportyBetClient", RejectedClient)
    monkeypatch.setattr(pipeline, "fetch_fixtures", lambda: fallback.copy())
    monkeypatch.setattr(sys, "argv", ["sportybet_live_pipeline.py", "--output", str(output)])

    pipeline.main()

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["fixture_count"] == 1
    assert payload["fallback_mode"] == "fixture_only_no_odds_or_market_ids"
    assert payload["feed_error"]["upstream_code"] == "19411"
    assert payload["fixtures"][0]["markets"] == []
    assert payload["fixtures"][0]["odds_available"] is False



def test_pipeline_archives_complete_odds_snapshot_when_supabase_is_configured(monkeypatch, tmp_path):
    from predictivewinning import audit

    writes = []
    monkeypatch.setattr(audit, "_supabase_config", lambda: ("https://example.supabase.co", "secret"))
    monkeypatch.setattr(audit, "_request", lambda method, path, body=None: writes.append((method, path, body)))
    snapshot = {
        "captured_at": "2026-12-08T10:00:00+00:00",
        "source": "SportyBet",
        "fixtures": [{
            "event_id": "evt-1", "home": "A", "away": "B",
            "markets": [{
                "market_id": "18", "name": "Total goals", "specifier": "total=2.5",
                "outcomes": [
                    {"outcome_id": "over", "name": "Over", "odds": 1.22, "active": True},
                    {"outcome_id": "under", "name": "Under", "odds": 8.5, "active": True},
                    {"outcome_id": "closed", "name": "Closed", "odds": 2.9, "active": False},
                ],
            }],
        }],
    }

    result = audit.record_odds_snapshot(snapshot)

    assert result["status"] == "persisted"
    assert result["active_outcome_count"] == 2
    assert result["priced_active_outcome_count"] == 2
    assert len(result["snapshot_sha256"]) == 64
    method, path, body = writes[0]
    assert method == "POST" and path == ""
    assert body["status"] == "ODDS_SNAPSHOT"
    assert body["payload"]["snapshot"] == snapshot
    assert body["payload"]["training_eligible"] is False


def test_odds_snapshot_archive_fails_closed_without_supabase(monkeypatch):
    from predictivewinning import audit

    monkeypatch.setattr(audit, "_supabase_config", lambda: None)
    try:
        audit.record_odds_snapshot({"fixtures": []})
    except audit.AuditStoreError as exc:
        assert "requires SUPABASE_URL" in str(exc)
    else:
        raise AssertionError("odds snapshot must not claim durable storage without Supabase")
