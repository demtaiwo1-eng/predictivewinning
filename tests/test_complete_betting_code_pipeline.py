from scripts.complete_betting_code_pipeline import eligible_approved_selections


def test_only_exact_live_validated_scanner_approvals_survive():
    approved = {
        "event_id": "event-1",
        "market_id": "18",
        "specifier": "total=4.5",
        "outcome_id": "over",
        "model_probability": 0.62,
        "model_validation": {"passed": True},
    }
    scan = {
        "approved_selections": [approved, {**approved, "outcome_id": "under"}],
    }
    validation = {
        "selections": [{
            "event_id": "event-1",
            "market_id": "18",
            "specifier": "total=4.5",
            "outcome_id": "over",
            "eligible_for_share_code": True,
        }],
    }

    assert eligible_approved_selections(scan, validation) == [approved]


def test_no_selection_when_exact_market_validation_is_missing():
    candidate = {
        "event_id": "event-1",
        "market_id": "18",
        "specifier": "total=4.5",
        "outcome_id": "over",
    }
    assert eligible_approved_selections(
        {"approved_selections": [candidate]},
        {"selections": []},
    ) == []


def test_duplicate_approved_legs_are_deduplicated():
    candidate = {
        "event_id": "event-1",
        "market_id": "18",
        "specifier": "total=4.5",
        "outcome_id": "over",
    }
    validation = {"selections": [{
        **candidate, "eligible_for_share_code": True,
    }]}
    assert eligible_approved_selections(
        {"approved_selections": [candidate, candidate]}, validation,
    ) == [candidate]
