from datetime import datetime, timedelta, timezone

from scripts.scan_non_result_markets import scan


class DummyModel:
    def predict(self, *args, **kwargs):
        raise AssertionError("No prediction should run for a stale snapshot")


def test_scan_fails_closed_when_snapshot_is_older_than_15_minutes():
    captured = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat()
    report = scan(
        {"source": "test", "captured_at": captured, "fixtures": [], "fixture_count": 0},
        DummyModel(),
    )
    assert report["approved_selection_count"] == 0
    assert report["freshness_error"]
    assert report["booking_code"] is None


def test_scan_fails_closed_when_snapshot_timestamp_is_in_future():
    captured = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    report = scan(
        {"source": "test", "captured_at": captured, "fixtures": [], "fixture_count": 0},
        DummyModel(),
    )
    assert report["approved_selection_count"] == 0
    assert report["freshness_error"]
    assert report["booking_code"] is None


def test_scan_accepts_fresh_utc_snapshot_envelope():
    captured = datetime.now(timezone.utc).isoformat()
    report = scan(
        {"source": "test", "captured_at": captured, "fixtures": [], "fixture_count": 0},
        DummyModel(),
    )
    assert report["approved_selection_count"] == 0
    assert report["freshness_error"] is None
