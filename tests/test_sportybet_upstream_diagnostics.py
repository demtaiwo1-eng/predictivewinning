import json
import time
from predictivewinning import sportybet


class _Response:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_provider_business_rejection_preserves_safe_diagnostics(monkeypatch):
    monkeypatch.setattr(sportybet, "MIN_INTERVAL", 0)
    monkeypatch.setattr(sportybet.urllib.request, "urlopen", lambda *a, **k: _Response({
        "bizCode": 19411, "bizMsg": "request rejected"
    }))
    client = sportybet.SportyBetClient()
    client.last_request = time.monotonic()
    try:
        client._request("/factsCenter/pcUpcomingEvents?pageNum=1")
    except sportybet.SportyBetError as exc:
        assert exc.code == "UPSTREAM_REJECTED"
        assert exc.upstream_code == "19411"
        assert exc.upstream_message == "request rejected"
        assert exc.request_path == "/factsCenter/pcUpcomingEvents"
    else:
        raise AssertionError("provider business rejection must fail closed")
