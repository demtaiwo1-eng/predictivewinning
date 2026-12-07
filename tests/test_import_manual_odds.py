import csv
from datetime import datetime, timezone
import pytest
from scripts.import_manual_odds import build_snapshot


FIELDS = [
    "event_id", "kickoff", "home", "away", "competition", "country",
    "market_id", "specifier", "outcome_id", "market_type", "selection",
    "line", "odds", "odds_last_update",
]


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def sample(**updates):
    row = {
        "event_id": "sportybet-event-123",
        "kickoff": "2026-12-08T17:00:00+01:00",
        "home": "Celtic", "away": "Hearts",
        "competition": "SCO_1_premiership", "country": "Scotland",
        "market_id": "market-456", "specifier": "total=0.5",
        "outcome_id": "outcome-789", "market_type": "first_half_total_goals",
        "selection": "Over", "line": "0.5", "odds": "3.20",
        "odds_last_update": "2026-12-08T15:55:00+00:00",
    }
    row.update(updates)
    return row


def test_import_is_keyless_and_never_bookable(tmp_path):
    path = tmp_path / "odds.csv"
    write_csv(path, [sample()])
    snapshot = build_snapshot(path, datetime.fromisoformat("2026-12-08T16:00:00+00:00"))
    assert snapshot["api_key_required"] is False
    assert snapshot["external_api_called"] is False
    assert snapshot["fixture_count"] == 1
    assert snapshot["market_count"] == 1
    assert snapshot["fixtures"][0]["markets"][0]["market_id"] == "market-456"
    assert snapshot["fixtures"][0]["markets"][0]["booking_compatible"] is False
    assert snapshot["wager_placed"] is False


def test_rejects_competition_outside_validated_five(tmp_path):
    path = tmp_path / "odds.csv"
    write_csv(path, [sample(competition="ENG_1_premier-league")])
    with pytest.raises(ValueError, match="unsupported competition"):
        build_snapshot(path)


def test_rejects_naive_timestamps(tmp_path):
    path = tmp_path / "odds.csv"
    write_csv(path, [sample(kickoff="2026-12-08T17:00:00")])
    with pytest.raises(ValueError, match="timezone offset"):
        build_snapshot(path)


def test_rejects_conflicting_fixture_metadata(tmp_path):
    path = tmp_path / "odds.csv"
    write_csv(path, [sample(), sample(home="Rangers")])
    with pytest.raises(ValueError, match="conflicting fixture metadata"):
        build_snapshot(path)


def test_manual_snapshot_never_enables_share_code_or_staking(tmp_path):
    from datetime import datetime, timezone
    from scripts.audit_market_snapshot import build_audit
    path = tmp_path / "odds.csv"
    write_csv(path, [sample()])
    captured = datetime.now(timezone.utc)
    snapshot = build_snapshot(path, captured)
    report = build_audit(snapshot, captured)
    assert report["share_code_generation_enabled"] is False
    assert report["booking_compatible"] is False
    assert report["automatic_staking_enabled"] is False
    assert report["booking_code"] is None


def test_rejects_manual_odds_outside_requested_band(tmp_path):
    path = tmp_path / "odds.csv"
    write_csv(path, [sample(odds="3.61")])
    with pytest.raises(ValueError, match="between 2.80 and 3.60"):
        build_snapshot(path)
