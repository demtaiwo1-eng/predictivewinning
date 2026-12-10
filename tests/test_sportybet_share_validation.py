import time

import pytest

from predictivewinning.sportybet import validate_and_book


class FakeClient:
    def __init__(self, fixture_status="not start", market_status="0", odds=3.0):
        self.fixture_status = fixture_status
        self.market_status = market_status
        self.odds = odds
        self.share_called = False

    def get_fixtures(self, **kwargs):
        return {
            "fixtures": [{
                "sport_id": "sr:sport:1",
                "sport_id": "sr:sport:1",
        "event_id": "event-1",
                "home": "Home",
                "away": "Away",
                "kickoff_ms": int(time.time() * 1000) + 3_600_000,
                "kickoff": "2099-01-01T12:00:00+00:00",
                "status": self.fixture_status,
                "markets": [{
                    "market_id": "18",
                    "name": "Total Cards",
                    "specifier": "total=4.5",
                    "status": self.market_status,
                    "outcomes": [{
                        "outcome_id": "over",
                        "name": "Over 4.5",
                        "odds": self.odds,
                        "active": True,
                    }],
                }],
            }],
        }

    def create_share_code(self, selections):
        self.share_called = True
        return {"status": "sportybet_share_code_created", "booking_code": "REALCODE"}


def selection():
    return {
        "sport_id": "sr:sport:1",
        "event_id": "event-1",
        "market_id": "18",
        "source_provider": "sportybet",
        "booking_compatible": True,
        "specifier": "total=4.5",
        "outcome_id": "over",
        "model_probability": 0.6,
        "model_market_key": "cards_over_4_5",
        "model_validation": {
            "passed": True,
            "sport_id": "sr:sport:1",
            "market_key": "cards_over_4_5",
            "test_matches": 50,
            "calibration_matches": 30,
            "brier": 0.20,
            "baseline_brier": 0.25,
            "log_loss": 0.60,
            "baseline_log_loss": 0.70,
            "ece": 0.02,
            "data_age_days": 2,
        },
    }


def test_missing_sportybet_provenance_or_exact_specifier_fails_closed():
    for overrides in (
        {"booking_compatible": False},
        {"booking_compatible": None},
        {"source_provider": "api-football"},
        {"specifier": None},
    ):
        client = FakeClient()
        row = selection()
        row.update(overrides)
        result = validate_and_book(client, [row])
        assert result["status"] == "validation_failed_no_booking_created"
        assert client.share_called is False

@pytest.mark.parametrize(
    ("fixture_status", "market_status", "expected_fragment"),
    [
        ("inplay", "0", "fixture is not confirmed upcoming"),
        ("not start", "1", "market is not confirmed active"),
        ("", None, "fixture is not confirmed upcoming"),
    ],
)

def test_share_request_is_blocked_when_live_fixture_or_market_not_active(
    fixture_status, market_status, expected_fragment
):
    client = FakeClient(fixture_status, market_status)
    result = validate_and_book(client, [selection()])

    assert result["status"] == "validation_failed_no_booking_created"
    assert any(expected_fragment in error for error in result["errors"])
    assert client.share_called is False



def test_live_odds_above_requested_ceiling_block_share_request():
    client = FakeClient(odds=4.01)
    result = validate_and_book(client, [selection()])

    assert result["status"] == "validation_failed_no_booking_created"
    assert any("outside the 2.00–4.00 booking range" in error for error in result["errors"])
    assert client.share_called is False


def test_upper_odds_boundary_4_00_is_accepted_by_final_share_validation():
    client = FakeClient(odds=4.00)
    result = validate_and_book(client, [selection()])
    assert result["status"] == "sportybet_share_code_created"
    assert client.share_called is True


def test_more_than_twelve_legs_never_reaches_share_code_request():
    client = FakeClient()
    result = validate_and_book(client, [selection() for _ in range(13)])
    assert result["status"] == "validation_failed_no_booking_created"
    assert client.share_called is False


def test_more_than_twelve_distinct_legs_are_rejected_before_live_fetch():
    client = FakeClient()
    rows = []
    for index in range(13):
        row = selection()
        row["event_id"] = f"event-{index}"
        rows.append(row)
    result = validate_and_book(client, rows)
    assert result["status"] == "validation_failed_no_booking_created"
    assert "1–12 selections" in result["errors"][0]
    assert client.share_called is False


def test_lower_odds_boundary_2_00_is_accepted_by_final_share_validation():
    client = FakeClient(odds=2.00)
    result = validate_and_book(client, [selection()])
    assert result["status"] == "sportybet_share_code_created"
    assert client.share_called is True


def test_odds_below_2_00_are_blocked_by_final_share_validation():
    client = FakeClient(odds=1.99)
    result = validate_and_book(client, [selection()])
    assert result["status"] == "validation_failed_no_booking_created"
    assert any("outside the 2.00–4.00 booking range" in error for error in result["errors"])
    assert client.share_called is False
