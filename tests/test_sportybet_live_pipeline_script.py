import json
import sys

from scripts import sportybet_live_pipeline as pipeline


def test_upstream_rejection_writes_explicit_empty_snapshot(monkeypatch, tmp_path):
    class RejectedClient:
        def get_fixtures(self, timeline_hours=720, max_pages=100):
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
        def get_fixtures(self, timeline_hours=720, max_pages=100):
            calls["timeline_hours"] = timeline_hours
            calls["max_pages"] = max_pages
            return {"captured_at": "2026-12-07T00:00:00+00:00", "fixture_count": 0, "fixtures": []}
    output = tmp_path / "snapshot.json"
    monkeypatch.setattr(pipeline, "SportyBetClient", CapturingClient)
    monkeypatch.setattr(sys, "argv", [
        "sportybet_live_pipeline.py", "--output", str(output), "--hours", "720", "--pages", "100"
    ])
    pipeline.main()
    assert calls == {"timeline_hours": 720, "max_pages": 100}
    assert json.loads(output.read_text(encoding="utf-8"))["fixture_count"] == 0



def test_upstream_rejection_uses_fixture_only_fallback_without_odds(monkeypatch, tmp_path):
    class RejectedClient:
        def get_fixtures(self, timeline_hours=720, max_pages=100):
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
