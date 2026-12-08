import json
import sys
from datetime import datetime, timedelta, timezone

from scripts import scan_non_result_markets as scanner
from scripts.scan_non_result_markets import market_feature, market_line, scan


class FakeModel:
    def __init__(self, passed=True):
        self.passed = passed

    def predict(self, competition, home, away, country=None):
        key = "corners_over_8_5"
        return {
            key: 0.40,
            "market_gates": {
                key: {
                    "passed": self.passed,
                    "sport_id": "sr:sport:1",
                    "market_key": key,
                    "test_matches": 80,
                    "calibration_matches": 45,
                    "brier": 0.12,
                    "baseline_brier": 0.18,
                    "log_loss": 0.38,
                    "baseline_log_loss": 0.52,
                    "ece": 0.03,
                    "data_age_days": 2,
                }
            },
        }


def sample_snapshot():
    captured = datetime.now(timezone.utc)
    kickoff = captured + timedelta(hours=1)
    return {
        "source": "test",
        "captured_at": captured.isoformat(),
        "fixture_count": 1,
        "fixtures": [{
            "sport_id": "sr:sport:1",
            "event_id": "sr:match:123",
            "home": "Alpha",
            "away": "Beta",
            "league": "Serie A",
            "country": "Italy",
            "kickoff_ms": int(kickoff.timestamp() * 1000),
            "kickoff": kickoff.isoformat(),
            "markets": [{
                "market_id": "166",
                "name": "Corners - Over/Under",
                "specifier": "total=8.5",
                "outcomes": [
                    {"outcome_id": "12", "name": "Over 8.5", "odds": 3.2, "active": True},
                    {"outcome_id": "13", "name": "Under 8.5", "odds": 1.5, "active": True},
                ],
            }],
        }],
    }


def test_market_identification_and_line_parsing():
    assert market_feature("Corners - Over/Under") == "corners"
    assert market_feature("Cards - Over/Under") == "cards"
    assert market_feature("1st Half - Over/Under") == "first_half_goals"
    assert market_line("total=8.5") == 8.5


def test_only_gate_approved_positive_value_selections_are_exported():
    report = scan(sample_snapshot(), FakeModel(True))
    assert report["approved_selection_count"] == 1
    assert report["approved_selections"][0]["event_id"] == "sr:match:123"
    assert report["approved_selections"][0]["model_market_key"] == "corners_over_8_5"
    assert report["approved_selections"][0]["home_team"] == "Alpha"
    assert report["approved_selections"][0]["away_team"] == "Beta"
    assert report["approved_selections"][0]["market_name"] == "Corners - Over/Under"
    assert report["research_only_count"] == 0
    assert report["approval_minimum_odds"] == 2.8
    assert report["approval_maximum_odds"] == 3.6
    assert report["approved_selections"][0]["odds"] == 3.2
    assert any("2.80 and 3.60" in row["blocked_reason"] for row in report["blocked_value_or_price"])


def test_unvalidated_market_is_research_only_not_bookable():
    report = scan(sample_snapshot(), FakeModel(False))
    assert report["approved_selection_count"] == 0
    assert report["research_only_count"] == 2


def test_cli_reuses_captured_empty_snapshot_without_second_live_request(monkeypatch, tmp_path):
    model_path = tmp_path / "model.json"
    model_path.write_text("{}", encoding="utf-8")
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps({
        "source": "unavailable feed",
        "captured_at": "2026-12-07T12:00:00+00:00",
        "fixture_count": 0,
        "fixtures": [],
        "feed_error": {"code": "UPSTREAM_REJECTED", "message": "provider rejected request"},
    }), encoding="utf-8")
    report_path = tmp_path / "scan.json"
    approved_path = tmp_path / "approved.json"

    monkeypatch.setattr(scanner.IndependentEventModel, "from_dict", lambda _data: FakeModel())
    def unexpected_live_request(*_args, **_kwargs):
        raise AssertionError("The scanner must reuse the captured snapshot.")
    monkeypatch.setattr(scanner, "SportyBetClient", unexpected_live_request)
    monkeypatch.setattr(sys, "argv", [
        "scan_non_result_markets.py", "--model", str(model_path),
        "--snapshot", str(snapshot_path), "--output", str(report_path),
        "--approved-output", str(approved_path),
    ])

    scanner.main()

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["fixture_count"] == 0
    assert report["source_error"]["code"] == "UPSTREAM_REJECTED"
    assert report["approved_selections"] == []



def test_odds_above_six_are_not_approved_for_share_code():
    snapshot = sample_snapshot()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = 6.01
    report = scan(snapshot, FakeModel(True))
    assert report["approved_selection_count"] == 0
    assert report["blocked_value_or_price_count"] == 2
    assert any("between 1.50 and 6.00" in row["blocked_reason"] for row in report["blocked_value_or_price"])


def test_global_limit_and_kickoff_order_are_applied_across_hours():
    from datetime import datetime, timezone, timedelta

    snapshot = sample_snapshot()
    captured = datetime.fromisoformat(snapshot["captured_at"])
    fixtures = []
    for index in range(15):
        fixture = json.loads(json.dumps(snapshot["fixtures"][0]))
        fixture["event_id"] = f"event-{index:02d}"
        fixture["kickoff_ms"] = int((captured + timedelta(hours=index + 1)).timestamp() * 1000)
        fixture["kickoff"] = (captured + timedelta(hours=index + 1)).isoformat()
        fixtures.append(fixture)
    snapshot["fixtures"] = fixtures
    snapshot["fixture_count"] = len(fixtures)

    report = scan(snapshot, FakeModel(True))
    assert report["qualified_before_limit_count"] == 15
    assert report["selection_limit"] == 12
    assert report["approved_selection_count"] == 12
    assert [row["event_id"] for row in report["approved_selections"]] == [
        f"event-{index:02d}" for index in range(12)
    ]
    assert report["selection_strategy"] == "Full fixture set; chronological UTC kickoff order"
    assert "hourly_qualification_counts" not in report
    assert "kickoff_hour_lagos" not in report["approved_selections"][0]
    assert report["approved_selections"][0]["kickoff_utc"].endswith("+00:00")


def test_past_fixtures_are_excluded_from_approval():
    snapshot = sample_snapshot()
    snapshot["fixtures"][0]["kickoff_ms"] = 1
    report = scan(snapshot, FakeModel(True))
    assert report["approved_selection_count"] == 0


def test_timezone_naive_capture_timestamp_fails_closed():
    snapshot = sample_snapshot()
    snapshot["captured_at"] = "2026-12-07T00:00:00"
    report = scan(snapshot, FakeModel(True))
    assert report["approved_selection_count"] == 0
    assert report["selection_limit"] == 12
    assert "timezone-naive" in report["booking_status"]



def test_non_finite_live_odds_are_never_approved():
    snapshot = sample_snapshot()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = float("nan")
    report = scan(snapshot, FakeModel(True))
    assert report["approved_selection_count"] == 0
    assert any(
        "non-finite" in row["blocked_reason"]
        for row in report["blocked_value_or_price"]
    )


def test_non_finite_model_probabilities_are_research_only():
    class NonFiniteModel(FakeModel):
        def predict(self, competition, home, away, country=None):
            result = super().predict(competition, home, away, country)
            result["corners_over_8_5"] = float("nan")
            return result

    report = scan(sample_snapshot(), NonFiniteModel(True))
    assert report["approved_selection_count"] == 0
    assert report["research_only_count"] == 2
    assert all(
        "non-finite" in row["blocked_reason"]
        for row in report["research_only"]
    )



def test_discovery_band_prices_outside_approval_band_are_never_approved():
    snapshot = sample_snapshot()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = 2.79
    snapshot["fixtures"][0]["markets"][0]["outcomes"][1]["odds"] = 3.61
    report = scan(snapshot, FakeModel(True))
    assert report["minimum_odds"] == 1.5
    assert report["maximum_odds"] == 6.0
    assert report["approval_minimum_odds"] == 2.8
    assert report["approval_maximum_odds"] == 3.6
    assert report["approved_selection_count"] == 0
    assert report["blocked_value_or_price_count"] == 2
    assert all("2.80 and 3.60" in row["blocked_reason"] for row in report["blocked_value_or_price"])
