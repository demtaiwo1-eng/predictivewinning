from scripts.build_deep_odds_research import build_candidates


def test_filters_odds_and_includes_opposing_outcomes():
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
    assert candidate["model_probability"] is None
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
