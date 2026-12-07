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
