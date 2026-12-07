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
