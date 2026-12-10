from datetime import datetime, timezone, timedelta
from scripts.validate_market_prices import validate


def sample():
    now = datetime(2026, 12, 7, 9, 10, tzinfo=timezone.utc)
    snapshot = {
        "source": "test", "captured_at": now.isoformat(), "fixture_count": 1,
        "fixtures": [{
            "event_id": "event-1", "home": "Alpha", "away": "Beta",
            "status": "Not start", "kickoff": (now + timedelta(hours=2)).isoformat(),
            "markets": [{
                "market_id": "18", "name": "Over/Under", "specifier": "total=2.5",
                "status": 0, "outcomes": [
                    {"outcome_id": "12", "name": "Over 2.5", "odds": 3.1, "active": True}
                ]
            }]
        }]
    }
    scan = {"approved_selections": [], "research_only": [{
        "event_id": "event-1", "market_id": "18", "specifier": "total=2.5",
        "outcome_id": "12", "odds": 3.1, "selection": "Over 2.5",
        "model_probability": 0.6, "model_market_key": "goals_over_2_5",
        "model_validation": {"passed": True}
    }]}
    return now, snapshot, scan


def test_exact_market_price_match_still_requires_model_gate():
    now, snapshot, scan = sample()
    report = validate(snapshot, scan, now)
    assert report["exact_market_matches"] == 1
    assert report["eligible_selection_count"] == 1
    assert report["selections"][0]["market_integrity_passed"] is True
    assert report["selections"][0]["model_validation_passed"] is True
    assert report["share_code_requested"] is False
    assert report["wager_placed"] is False


def test_mismatched_price_is_blocked():
    now, snapshot, scan = sample()
    scan["research_only"][0]["odds"] = 3.3
    report = validate(snapshot, scan, now)
    assert report["exact_market_matches"] == 0
    assert report["eligible_selection_count"] == 0
    assert any("does not match" in x for x in report["selections"][0]["blockers"])


def test_failed_model_gate_blocks_exactly_matched_market():
    now, snapshot, scan = sample()
    scan["research_only"][0]["model_validation"]["passed"] = False
    report = validate(snapshot, scan, now)
    assert report["exact_market_matches"] == 1
    assert report["eligible_selection_count"] == 0


def test_stale_snapshot_blocks_all_selections():
    now, snapshot, scan = sample()
    snapshot["captured_at"] = (now - timedelta(minutes=20)).isoformat()
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 0
    assert any("older than 15 minutes" in x for x in report["selections"][0]["blockers"])


def test_inactive_outcome_is_blocked():
    now, snapshot, scan = sample()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["active"] = False
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 0

def test_missing_market_status_is_not_assumed_active():
    now, snapshot, scan = sample()
    del snapshot["fixtures"][0]["markets"][0]["status"]
    report = validate(snapshot, scan, now)
    assert report["exact_market_matches"] == 1
    assert report["eligible_selection_count"] == 0
    assert report["selections"][0]["market_integrity_passed"] is False
    assert any("status is missing" in x for x in report["selections"][0]["blockers"])

 
def test_exact_price_outside_requested_odds_band_is_blocked():
    now, snapshot, scan = sample()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = 1.99
    scan["research_only"][0]["odds"] = 1.99
    report = validate(snapshot, scan, now)
    assert report["exact_market_matches"] == 1
    assert report["eligible_selection_count"] == 0
    assert report["selections"][0]["market_integrity_passed"] is False
    assert any("2.00–4.00" in x for x in report["selections"][0]["blockers"])


def test_naive_snapshot_timestamp_is_rejected():
    now, snapshot, scan = sample()
    snapshot["captured_at"] = "2026-12-07T09:10:00"
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 0
    assert any("timestamp is missing or invalid" in x for x in report["selections"][0]["blockers"])


def test_upper_odds_boundary_is_inclusive_and_next_price_is_blocked():
    now, snapshot, scan = sample()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = 4.00
    scan["research_only"][0]["odds"] = 4.00
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 1

    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = 4.01
    scan["research_only"][0]["odds"] = 4.01
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 0
    assert any("2.00–4.00" in x for x in report["selections"][0]["blockers"])


def test_empty_specifier_is_valid_when_exact_market_identity_matches():
    now, snapshot, scan = sample()
    snapshot["fixtures"][0]["markets"][0]["specifier"] = None
    scan["research_only"][0]["specifier"] = ""
    report = validate(snapshot, scan, now)
    assert report["exact_market_matches"] == 1
    assert report["eligible_selection_count"] == 1
    assert report["selections"][0]["market_integrity_passed"] is True


def test_missing_event_market_or_outcome_identifier_fails_market_integrity():
    now, snapshot, scan = sample()
    scan["research_only"][0]["specifier"] = ""
    scan["research_only"][0]["event_id"] = ""
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 0
    assert report["selections"][0]["market_integrity_passed"] is False
    assert any("identifier is missing" in x for x in report["selections"][0]["blockers"])


def test_lower_odds_boundary_is_inclusive():
    now, snapshot, scan = sample()
    snapshot["fixtures"][0]["markets"][0]["outcomes"][0]["odds"] = 2.00
    scan["research_only"][0]["odds"] = 2.00
    report = validate(snapshot, scan, now)
    assert report["eligible_selection_count"] == 1
    assert report["selections"][0]["market_integrity_passed"] is True
