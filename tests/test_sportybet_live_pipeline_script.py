import json
import sys

from scripts import sportybet_live_pipeline as pipeline


def test_upstream_rejection_writes_explicit_empty_snapshot(monkeypatch, tmp_path):
    class RejectedClient:
        def get_fixtures(self):
            raise pipeline.SportyBetError("UPSTREAM_REJECTED", "provider rejected request")

    output = tmp_path / "snapshot.json"
    monkeypatch.setattr(pipeline, "SportyBetClient", RejectedClient)
    monkeypatch.setattr(sys, "argv", ["sportybet_live_pipeline.py", "--output", str(output)])

    pipeline.main()

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["fixture_count"] == 0
    assert payload["fixtures"] == []
    assert payload["feed_error"]["code"] == "UPSTREAM_REJECTED"
