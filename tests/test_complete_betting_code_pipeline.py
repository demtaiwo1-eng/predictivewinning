from scripts.complete_betting_code_pipeline import (
    eligible_approved_selections,
    summarize_live_model_coverage,
)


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
    validation = {"selections": [{**candidate, "eligible_for_share_code": True}]}
    assert eligible_approved_selections(
        {"approved_selections": [candidate, candidate]}, validation,
    ) == [candidate]


def test_empty_specifier_is_allowed_when_exact_identity_is_unambiguous():
    candidate = {
        "event_id": "event-2",
        "market_id": "166",
        "specifier": None,
        "outcome_id": "yes",
    }
    validation_row = {
        "event_id": "event-2",
        "market_id": "166",
        "specifier": "",
        "outcome_id": "yes",
        "eligible_for_share_code": True,
    }
    assert eligible_approved_selections(
        {"approved_selections": [candidate]},
        {"selections": [validation_row]},
    ) == [candidate]


def test_missing_event_market_or_outcome_id_is_never_eligible():
    valid_validation = {"selections": [{
        "event_id": "event-3",
        "market_id": "166",
        "specifier": "",
        "outcome_id": "yes",
        "eligible_for_share_code": True,
    }]}
    incomplete = [
        {"market_id": "166", "outcome_id": "yes"},
        {"event_id": "event-3", "outcome_id": "yes"},
        {"event_id": "event-3", "market_id": "166"},
    ]
    assert eligible_approved_selections(
        {"approved_selections": incomplete}, valid_validation,
    ) == []


def test_live_model_coverage_reports_only_validated_competition_overlap():
    snapshot = {
        "fixtures": [
            {"league": "Premier League"},
            {"league": "Premier League"},
            {"league": "Serie B"},
        ]
    }
    scan = {
        "research_only": [
            {
                "competition": "Premier League",
                "model_validation": {
                    "passed": False,
                    "reasons": ["holdout sample too small"],
                },
            },
            {
                "competition": "Serie B",
                "model_validation": {"passed": True, "reasons": []},
            },
        ],
        "approved_selections": [],
    }
    result = summarize_live_model_coverage(snapshot, scan)
    assert result["live_fixture_counts_by_competition"] == {
        "Premier League": 2, "Serie B": 1,
    }
    assert result["validated_live_competitions"] == ["Serie B"]
    assert result["validated_live_model_estimate_count"] == 1
    assert result["has_validated_live_competition_overlap"] is True


def test_no_passing_model_for_live_competitions_is_explicit():
    snapshot = {"fixtures": [{"league": "Premier League"}]}
    scan = {
        "research_only": [{
            "competition": "Premier League",
            "model_validation": {
                "passed": False,
                "reasons": ["calibration failed"],
            },
        }],
        "approved_selections": [],
    }
    result = summarize_live_model_coverage(snapshot, scan)
    assert result["has_validated_live_competition_overlap"] is False
    assert result["validated_live_model_estimate_count"] == 0
    assert result["model_gate_blocker_counts"] == {"calibration failed": 1}
