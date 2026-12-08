from scripts.build_deep_odds_research import build_candidates


def test_filters_odds_and_computes_market_consensus_and_opposition():
    snapshot = {
        "captured_at": "2026-12-07T10:00:00+00:00",
        "fixtures": [{
            "event_id": "e1", "home": "Alpha", "away": "Beta",
            "markets": [{
                "market_id": "18", "name": "Goals", "specifier": "total=2.5",
                "outcomes": [
                    {"outcome_id": "o1", "name": "Over", "odds": 3.4, "active": True},
                    {"outcome_id": "o2", "name": "Under", "odds": 1.7, "active": True},
                    {"outcome_id": "o3", "name": "Other", "odds": 5.2, "active": True},
                ],
            }],
        }],
    }
    report = build_candidates(snapshot)
    assert report["candidate_count"] == 3
    candidate = next(x for x in report["candidates"] if x["decimal_odds"] == 3.4)
    assert candidate["decimal_odds"] == 3.4
    assert candidate["opposing_outcomes"][0]["name"] == "Under"
    assert candidate["raw_implied_probability"] == round(1 / 3.4, 6)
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
                {"outcome_id": "a", "name": "A", "odds": 2.8, "active": True},
                {"outcome_id": "b", "name": "B", "odds": 3.6, "active": True},
                {"outcome_id": "c", "name": "C", "odds": 3.0, "active": False},
                {"outcome_id": "d", "name": "D", "odds": 3.61, "active": True},
            ],
        }],
    }]}
    report = build_candidates(snapshot)
    assert [x["decimal_odds"] for x in report["candidates"]] == [3.61, 3.6, 2.8]
    assert all(x["booking_eligible"] is False for x in report["candidates"])


def test_joins_independent_model_only_on_exact_market_identity():
    snapshot = {"fixtures": [{
        "event_id": "e3", "home": "Home", "away": "Away",
        "markets": [{
            "market_id": "68", "name": "1st Half - Over/Under", "specifier": "total=0.5",
            "outcomes": [
                {"outcome_id": "12", "name": "Over 0.5", "odds": 3.2, "active": True},
                {"outcome_id": "13", "name": "Under 0.5", "odds": 3.0, "active": True},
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
    assert over["model_expected_value"] == round(0.61 * 3.2 - 1, 6)
    assert over["opposing_outcomes"][0]["independent_model_probability"] == 0.39
    assert over["opposing_outcomes"][0]["model_validation_passed"] is False
    assert report["model_approved_count"] == 0


def test_team_info_is_attached_as_context_without_changing_model_or_booking_decisions():
    snapshot = {"fixtures": [{
        "event_id": "e3", "home": "Home", "away": "Away",
        "markets": [{
            "market_id": "68", "name": "1st Half - Over/Under", "specifier": "total=0.5",
            "outcomes": [
                {"outcome_id": "12", "name": "Over 0.5", "odds": 3.2, "active": True},
                {"outcome_id": "13", "name": "Under 0.5", "odds": 3.0, "active": True},
            ],
        }],
    }]}
    scan = {"research_only": [{
        "event_id": "e3", "market_id": "68", "specifier": "total=0.5",
        "outcome_id": "12", "model_probability": 0.61,
        "model_validation": {"passed": False, "test_matches": 23},
    }]}
    team_info = {"records": [{
        "event_id": "e3", "home": "Home", "away": "Away",
        "source_url": "https://www.sportybet.com/ng/sport/football/example/sr:match:123",
        "recent_form": {"home": [{"result": "W", "match_date": None, "match_id": None}], "away": []},
        "data_quality": {"event_id_exact_match": True, "model_input_eligible": False},
    }]}
    report = build_candidates(snapshot, scan, team_info)
    candidate = next(x for x in report["candidates"] if x["outcome_id"] == "12")
    assert report["team_info_context_count"] == 1
    assert candidate["team_info_context_available"] is True
    assert candidate["independent_model_probability"] == 0.61
    assert candidate["model_validation_passed"] is False
    assert candidate["booking_eligible"] is False
    assert report["team_info_context"]["model_use"] == "context_only_not_a_probability_input"


def test_team_info_fixture_mismatch_is_not_attached():
    snapshot = {"fixtures": [{
        "event_id": "e4", "home": "Home", "away": "Away",
        "markets": [{
            "market_id": "18", "name": "Goals",
            "outcomes": [{"outcome_id": "o1", "name": "Over", "odds": 3.1, "active": True}],
        }],
    }]}
    team_info = {"records": [{
        "event_id": "e4", "home": "Other Home", "away": "Away",
        "data_quality": {"event_id_exact_match": True},
    }]}
    report = build_candidates(snapshot, team_info=team_info)
    assert report["team_info_context_count"] == 0
    assert report["candidates"][0]["team_info_context_available"] is False


def test_variable_odds_coverage_is_reported_per_fixture_without_padding():
    snapshot = {"fixtures": [
        {
            "event_id": "many", "home": "A", "away": "B",
            "markets": [
                {"market_id": "1", "name": "Market one", "outcomes": [
                    {"outcome_id": "a", "name": "A", "odds": 3.0, "active": True},
                    {"outcome_id": "b", "name": "B", "odds": 1.5, "active": True},
                ]},
                {"market_id": "2", "name": "Market two", "outcomes": [
                    {"outcome_id": "c", "name": "C", "odds": 3.2, "active": True},
                    {"outcome_id": "d", "name": "D", "odds": None, "active": True},
                    {"outcome_id": "e", "name": "E", "odds": 4.0, "active": False},
                ]},
            ],
        },
        {
            "event_id": "few", "home": "C", "away": "D",
            "markets": [{"market_id": "3", "name": "Sparse market", "outcomes": [
                {"outcome_id": "f", "name": "F", "odds": 2.9, "active": True},
            ]}],
        },
        {"event_id": "none", "home": "E", "away": "F", "markets": []},
    ]}
    report = build_candidates(snapshot)
    coverage = report["fixture_odds_coverage"]
    assert coverage["fixture_count"] == 3
    assert coverage["fixtures_with_markets"] == 2
    assert coverage["fixtures_without_markets"] == 1
    assert coverage["total_markets_observed"] == 3
    assert coverage["total_active_outcomes_observed"] == 5
    assert coverage["total_priced_active_outcomes"] == 4
    assert coverage["total_outcomes_in_research_odds_band"] == 4
    per_fixture = {row["event_id"]: row for row in coverage["per_fixture"]}
    assert per_fixture["many"]["market_count"] == 2
    assert per_fixture["many"]["active_outcome_count"] == 4
    assert per_fixture["many"]["priced_active_outcome_count"] == 3
    assert per_fixture["many"]["coverage_status"] == "partial_active_prices"
    assert per_fixture["few"]["market_count"] == 1
    assert per_fixture["few"]["odds_in_research_band_count"] == 1
    assert per_fixture["none"]["market_count"] == 0
    assert per_fixture["none"]["coverage_status"] == "no_markets"
    assert len(report["candidates"]) == 4
    assert coverage["policy"].startswith("variable_market_and_outcome_counts_are_expected")



def test_research_odds_band_includes_1_50_through_6_00_inclusively():
    snapshot = {"fixtures": [{
        "event_id": "range-check", "home": "A", "away": "B",
        "markets": [{
            "market_id": str(index), "name": "Market",
            "outcomes": [{
                "outcome_id": str(index), "name": f"Outcome {odds}",
                "odds": odds, "active": True,
            }],
        } for index, odds in enumerate((1.49, 1.50, 6.00, 6.01))],
    }]}
    report = build_candidates(snapshot)
    assert report["odds_filter"] == {
        "minimum_decimal": 1.50, "maximum_decimal": 6.00
    }
    assert [row["decimal_odds"] for row in report["candidates"]] == [6.00, 1.50]
