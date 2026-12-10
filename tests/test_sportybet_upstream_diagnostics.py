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


def test_external_provider_ids_are_never_sent_to_sportybet(monkeypatch):
    from predictivewinning.sportybet import validate_and_book

    class Client:
        def get_fixtures(self, **kwargs):
            return {"fixtures": []}
        def create_share_code(self, selections):
            raise AssertionError("must never send external provider IDs")

    result = validate_and_book(Client(), [{
        "event_id": "api-football:123",
        "market_id": "42",
        "outcome_id": "Over 0.5",
        "booking_compatible": False,
        "source_provider": "api-football",
    }])
    assert result["booking_code"] is None
    assert result["wager_placed"] is False
    assert any("external odds-provider IDs" in error for error in result["errors"])


def test_non_staking_share_code_generation_is_disabled_by_default():
    from predictivewinning import sportybet
    assert sportybet.SHARE_CODE_ENABLED is False


def test_http_429_is_not_retried_and_retry_after_blocks_followup(monkeypatch):
    monkeypatch.setattr(sportybet, "MIN_INTERVAL", 0)
    calls = []
    def limited(*args, **kwargs):
        calls.append(1)
        raise sportybet.urllib.error.HTTPError(
            "https://www.sportybet.com/api/ng/feed", 429, "Too Many Requests",
            {"Retry-After": "120"}, None
        )
    monkeypatch.setattr(sportybet.urllib.request, "urlopen", limited)
    client = sportybet.SportyBetClient()
    for _ in range(2):
        try:
            client._request("/factsCenter/pcUpcomingEvents")
        except sportybet.SportyBetError as exc:
            assert exc.code == "RATE_LIMITED"
        else:
            raise AssertionError("HTTP 429 must fail closed")
    assert len(calls) == 1
    assert client.cooldown_until > time.monotonic() + 110


def test_provider_19411_sets_client_cooldown(monkeypatch):
    monkeypatch.setattr(sportybet, "MIN_INTERVAL", 0)
    calls = []
    def limited(*args, **kwargs):
        calls.append(1)
        return _Response({"bizCode": 19411, "bizMsg": "rate limit exceeded"})
    monkeypatch.setattr(sportybet.urllib.request, "urlopen", limited)
    client = sportybet.SportyBetClient()
    for _ in range(2):
        try:
            client._request("/factsCenter/pcUpcomingEvents")
        except sportybet.SportyBetError:
            pass
        else:
            raise AssertionError("provider rate limit must fail closed")
    assert len(calls) == 1
    assert client.cooldown_until > time.monotonic() + 800
