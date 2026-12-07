from scripts.build_deep_odds_research import build_candidates


def test_filters_odds_and_computes_market_consensus_and_opposition():
    snapshot = {
        "captured_at": "2026-12-07T10:00:00+00:00",
        "fixtures": [{
            "event_id": "e1", "home": "Alpha", "away": "Beta",
            "markets": [{
                "market_id": "18", "name": "Goals", "specifier": "total=2.5",
                "outcomes": [
                    {"outcome_id": "o1", "name": "Over", "odds": 2.4, "active": True},
                    {"outcome_id": "o2", "name": "Under", "odds": 1.7, "active": True},
                    {"outcome_id": "o3", "name": "Other", "odds": 5.2, "active": True},
                ],
            }],
        }],
    }
    report = build_candidates(snapshot)
    assert report["candidate_count"] == 1
    candidate = report["candidates"][0]
    assert candidate["decimal_odds"] == 2.4
    assert candidate["opposing_outcomes"][0]["name"] == "Under"
    assert candidate["raw_implied_probability"] == round(1 / 2.4, 6)
    assert candidate["market_normalized_probability"] is not None
    assert candidate["independent_model_probability"] is None
    assert candidate["probability_source"] == "bookmaker_market_normalization_only"
    assert candidate["booking_eligible"] is False
    assert report["booking_requests_made"] == 0


def test_odds_range_is_inclusive_and_inactive_outcomes_are_excluded():
    snapshot = {"fixtures": [{
        "event_id": "e2", "home": "Gamma", "away": "Delta",
        "markets": [{
            "market_id": "23", "name": "Cards",
            "outcomes": [
                {"outcome_id": "a", "name": "A", "odds": 2.0, "active": True},
                {"outcome_id": "b", "name": "B", "odds": 5.0, "active": True},
                {"outcome_id": "c", "name": "C", "odds": 3.0, "active": False},
                {"outcome_id": "d", "name": "D", "odds": 1.99, "active": True},
            ],
        }],
    }]}
    report = build_candidates(snapshot)
    assert [x["decimal_odds"] for x in report["candidates"]] == [5.0, 2.0]
    assert all(x["booking_eligible"] is False for x in report["candidates"])


def test_joins_independent_model_only_on_exact_market_identity():
    snapshot = {"fixtures": [{
        "event_id": "e3", "home": "Home", "away": "Away",
        "markets": [{
            "market_id": "68", "name": "1st Half - Over/Under", "specifier": "total=0.5",
            "outcomes": [
                {"outcome_id": "12", "name": "Over 0.5", "odds": 2.2, "active": True},
                {"outcome_id": "13", "name": "Under 0.5", "odds": 1.8, "active": True},
            ],
        }],
    }]}
    scan = {"research_only": [
        {"event_id": "e3", "market_id": "68", "specifier": "total=0.5",
         "outcome_id": "12", "model_probability": 0.61,
         "model_validation": {"passed": False, "test_matches": 23}},
        {"event_id": "e3", "market_id": "68", "specifier": "total=0.5",
         "outcome_id": "13", "model_probability": 0.39,
         "model_validation": {"passed": False, "test_matches": 23}},
        {"event_id": "e3", "market_id": "68", "specifier": "total=1.5",
         "outcome_id": "12", "model_probability": 0.91,
         "model_validation": {"passed": True}},
    ]}
    report = build_candidates(snapshot, scan)
    over = next(x for x in report["candidates"] if x["outcome_id"] == "12")
    assert over["independent_model_probability"] == 0.61
    assert over["model_validation_passed"] is False
    assert over["model_expected_value"] == round(0.61 * 2.2 - 1, 6)
    assert over["opposing_outcomes"][0]["independent_model_probability"] == 0.39
    assert over["opposing_outcomes"][0]["model_validation_passed"] is False
    assert report["model_approved_count"] == 0
