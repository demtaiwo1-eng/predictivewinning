from scripts.publish_prediction_research import build_report


def test_report_includes_passed_pending_and_price_blocked_predictions():
    scan = {
        "source": "test-feed",
        "captured_at": "2026-12-07T10:00:00Z",
        "fixture_count": 3,
        "approved_selections": [{"event_id": "1", "outcome_id": "11", "model_probability": 0.6, "home_team": "Approved FC", "away_team": "Validated FC", "market_name": "Cards Over/Under", "odds": 3.1}],
        "research_only": [{"event_id": "2", "home_team": "A", "away_team": "B",
                           "blocked_reason": "Market-specific validation gate has not passed."}],
        "blocked_value_or_price": [{"event_id": "3", "blocked_reason": "No positive expected value at the current live price."}],
    }
    result = build_report(scan)
    assert result["prediction_count"] == 3
    passed = next(row for row in result["predictions"] if row["validation_status"] == "validation_passed")
    assert passed["home_team"] == "Approved FC"
    assert passed["market_name"] == "Cards Over/Under"
    assert passed["odds"] == 3.1
    assert result["status_counts"] == {
        "validation_passed": 1,
        "validation_pending": 1,
        "blocked_price_or_value": 1,
    }
    assert result["booking"] == {
        "attempted": False, "share_code_requested": False, "wager_placed": False
    }
    assert result["validation_policy"]["thresholds_changed"] is False


def test_empty_scan_produces_valid_empty_feed():
    result = build_report({"fixture_count": 0})
    assert result["prediction_count"] == 0
    assert result["predictions"] == []


def test_fixture_market_estimates_are_not_collapsed_when_bookmaker_ids_are_absent():
    scan = {"approved_selections": [], "research_only": [], "blocked_value_or_price": []}
    fixture_feed = {
        "fixture_count": 1,
        "fixtures": [{"event_id": "123"}],
        "predictions": [
            {"event_id": "123", "model_market_key": "cards_over_4_5", "selection": "Over 4.5",
             "model_probability": 0.55, "validation_status": "validation_pending"},
            {"event_id": "123", "model_market_key": "corners_over_8_5", "selection": "Over 8.5",
             "model_probability": 0.62, "validation_status": "validation_pending"},
        ],
    }
    report = build_report(scan, fixture_feed)
    assert report["prediction_count"] == 2
    assert {row["model_market_key"] for row in report["predictions"]} == {
        "cards_over_4_5", "corners_over_8_5"
    }

def test_exact_live_price_research_is_published_without_approving_a_bet():
    scan = {
        "fixture_count": 1,
        "research_only": [{
            "event_id": "evt-1", "market_id": "18", "specifier": "total=2.5",
            "outcome_id": "12", "home_team": "Alpha", "away_team": "Beta",
            "market_name": "Over/Under", "selection": "Over 2.5", "odds": 2.1,
            "model_probability": 0.6, "model_validation": {"passed": False},
            "blocked_reason": "Market-specific validation gate has not passed.",
        }],
        "approved_selections": [], "blocked_value_or_price": [],
    }
    validation = {"selections": [{
        "event_id": "evt-1", "market_id": "18", "specifier": "total=2.5",
        "outcome_id": "12", "captured_odds": 2.1, "market_integrity_passed": True,
        "model_validation_passed": False, "positive_expected_value": True,
        "blockers": ["historical model validation gate has not passed"],
    }]}
    report = build_report(scan, market_validation=validation)
    item = report["predictions"][0]
    assert item["availability_tier"] == "live_market_research"
    assert item["validation_status"] == "live_price_research_only"
    assert item["market_integrity_passed"] is True
    assert item["exact_live_price"] == 2.1
    assert item["model_validation_passed"] is False
    assert item["is_bet"] is False
    assert report["booking"]["share_code_requested"] is False


def test_fixture_only_estimates_never_receive_a_live_price():
    fixture_feed = {"fixture_count": 1, "predictions": [{
        "event_id": "evt-2", "home_team": "Gamma", "away_team": "Delta",
        "market_name": "Corners over 8.5", "model_probability": 0.62,
        "market_id": None, "outcome_id": None, "odds": None,
    }]}
    report = build_report({"fixture_count": 0}, fixture_feed)
    item = report["predictions"][0]
    assert item["availability_tier"] == "fixture_estimate"
    assert item["exact_live_price"] is None
    assert item["market_integrity_passed"] is False
