import csv
import json
from datetime import date

from scripts.audit_league_one_cards_sources import audit
from scripts.train_independent_event_model import validate_league_one_cards_training_rows


def _registry(path, sources):
    path.write_text(json.dumps({
        "registry_version": 1,
        "competition_id": "ENG_3_league-one",
        "market": "cards",
        "sources": sources,
    }), encoding="utf-8")
    return path


def _source(source_id="permitted-test-source", **overrides):
    item = {
        "source_id": source_id,
        "source_name": "Test source",
        "source_url": "https://example.invalid/dataset",
        "license": "Test-only licence fixture",
        "license_evidence_url": "https://example.invalid/license",
        "machine_learning_training": True,
        "access_cost_usd": 0,
        "subscription_required": False,
        "payment_card_required": False,
        "paid_upgrade_required_for_scope": False,
        "admission_record": {
            "permission_status": "verified",
            "permission_basis": "explicit_compatible_license",
            "permission_evidence_url": "https://example.invalid/license",
            "permission_scope": ["ENG_3_league-one", "cards", "machine_learning_training", "derived_model_deployment"],
            "upstream_provenance_verified": True,
            "upstream_providers": ["Test source"],
            "zero_cost_verified": True,
        },
        "competition_coverage": ["ENG_3_league-one"],
        "market_coverage": ["cards"],
    }
    item.update(overrides)
    return item


def _row(day, home, away, source_id="permitted-test-source", **overrides):
    row = {
        "date": day,
        "competition": "ENG_3_league-one",
        "home_team": home,
        "away_team": away,
        "home_cards": "2",
        "away_cards": "3",
        "cards_source_id": source_id,
        "cards_source_url": "https://example.invalid/dataset",
        "cards_definition": "yellow_plus_red",
    }
    row.update(overrides)
    return row


def _write_rows(path, rows):
    fields = [
        "date", "competition", "home_team", "away_team", "home_cards",
        "away_cards", "cards_source_id", "cards_source_url", "cards_definition",
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_open_matchday_and_football_data_rows_are_rejected_for_ml_training(tmp_path):
    registry = _registry(tmp_path / "registry.json", [
        _source(
            "open_matchday",
            source_url="https://github.com/oladeeayo/open-matchday",
            machine_learning_training=False,
        ),
        _source(
            "football_data_co_uk",
            source_url="https://football-data.co.uk/data",
            machine_learning_training=False,
        ),
    ])
    rows = [
        _row("2026-11-01", "Alpha", "Beta", "open_matchday",
             cards_source_url="https://github.com/oladeeayo/open-matchday"),
        _row("2026-11-02", "Gamma", "Delta", "football_data_co_uk",
             cards_source_url="https://football-data.co.uk/data"),
    ]
    source = _write_rows(tmp_path / "candidate.csv", rows)
    report, eligible = audit(source, registry, today=date(2026, 12, 7))
    assert eligible == []
    assert report["eligible_matches"] == 0
    assert report["rejected_rows"]["source_does_not_permit_ml_training"] == 2
    assert report["approval_status"] == "research_only"


def test_cc_by_source_without_league_one_cards_coverage_is_rejected(tmp_path):
    registry = _registry(tmp_path / "registry.json", [
        _source(
            "wyscout",
            source_url="https://figshare.com/collections/Soccer_match_event_dataset/4415000",
            license="CC BY 4.0",
            license_evidence_url="https://www.nature.com/articles/s41597-019-0247-7",
            competition_coverage=["ENG_1_premier-league"],
            market_coverage=["event_cards"],
        )
    ])
    row = _row("2026-11-01", "Alpha", "Beta", "wyscout",
               cards_source_url="https://figshare.com/collections/Soccer_match_event_dataset/4415000")
    report, eligible = audit(_write_rows(tmp_path / "candidate.csv", [row]), registry,
                             today=date(2026, 12, 7))
    assert eligible == []
    assert report["rejected_rows"]["source_does_not_cover_league_one"] == 1


def test_results_only_cc_by_source_cannot_supply_card_labels(tmp_path):
    registry = _registry(tmp_path / "registry.json", [
        _source(
            "english_results",
            source_url="https://github.com/seanelvidge/England-football-results",
            license="CC BY 4.0",
            license_evidence_url="https://github.com/seanelvidge/England-football-results",
            market_coverage=["results"],
        )
    ])
    row = _row("2026-11-01", "Alpha", "Beta", "english_results",
               cards_source_url="https://github.com/seanelvidge/England-football-results")
    report, eligible = audit(_write_rows(tmp_path / "candidate.csv", [row]), registry,
                             today=date(2026, 12, 7))
    assert eligible == []
    assert report["rejected_rows"]["source_does_not_cover_aggregate_cards"] == 1


def test_only_verified_scope_rows_enter_eligible_output_and_dates_are_chronological(tmp_path):
    registry = _registry(tmp_path / "registry.json", [_source()])
    rows = []
    for index in range(100):
        day = date(2025, 1, 1).fromordinal(date(2025, 1, 1).toordinal() + index)
        rows.append(_row(day.isoformat(), f"Home {index}", f"Away {index}"))
    report, eligible = audit(_write_rows(tmp_path / "candidate.csv", rows), registry,
                             today=date(2025, 5, 1))
    assert len(eligible) == 100
    assert report["train_matches"] == 60
    assert report["calibration_matches"] == 20
    assert report["test_matches"] == 20
    assert report["test_sample_gap"] == 30
    assert report["sample_floor_met"] is False
    assert report["fresh_within_365_days"] is True
    assert report["candidate_observations_by_source"]["permitted-test-source"] == 100
    assert report["non_overlapping_candidate_observations_by_source"]["permitted-test-source"] == 100
    assert report["admitted_observations_by_source"]["permitted-test-source"] == 100


def test_unknown_sources_bad_dates_and_wrong_card_definitions_are_blocked(tmp_path):
    registry = _registry(tmp_path / "registry.json", [_source()])
    rows = [
        _row("2026-11-01", "Alpha", "Beta", "not-registered"),
        _row("not-a-date", "Gamma", "Delta"),
        _row("2026-11-03", "Epsilon", "Zeta", cards_definition="fouls"),
    ]
    report, eligible = audit(_write_rows(tmp_path / "candidate.csv", rows), registry,
                             today=date(2026, 12, 7))
    assert eligible == []
    assert report["rejected_rows"]["source_id_not_registered"] == 1
    assert report["rejected_rows"]["card_definition_not_yellow_plus_red"] == 1
    assert report["invalid_date_rows"] == 1



def test_paid_or_unverified_access_cost_is_rejected_even_with_ml_permission(tmp_path):
    cases = [
        ({"access_cost_usd": 29.99}, "source_cost_not_verified_zero"),
        ({"subscription_required": True}, "source_requires_subscription_or_unverified"),
        ({"payment_card_required": True}, "source_requires_payment_card_or_unverified"),
        ({"paid_upgrade_required_for_scope": True}, "source_scope_requires_paid_upgrade_or_unverified"),
        ({"access_cost_usd": None}, "source_cost_not_verified_zero"),
        ({"access_cost_usd": False}, "source_cost_not_verified_zero"),
        ({"access_cost_usd": "0"}, "source_cost_not_verified_zero"),
    ]
    for overrides, expected in cases:
        registry = _registry(tmp_path / "registry.json", [_source(**overrides)])
        row = _row("2026-11-01", "Alpha", "Beta")
        report, eligible = audit(_write_rows(tmp_path / "candidate.csv", [row]), registry,
                                 today=date(2026, 12, 7))
        assert eligible == []
        assert report["rejected_rows"][expected] == 1


def test_permission_basis_scope_provenance_and_zero_cost_verification_are_mandatory(tmp_path):
    cases = [
        ({"permission_status": "not_verified"}, "permission_not_verified"),
        ({"permission_basis": "publicly_available"}, "permission_basis_not_accepted"),
        ({"permission_evidence_url": None}, "permission_evidence_missing"),
        ({"permission_scope": ["ENG_3_league-one", "cards"]}, "permission_scope_incomplete"),
        ({"upstream_provenance_verified": False}, "upstream_provenance_unverified"),
        ({"upstream_providers": []}, "upstream_provenance_unverified"),
        ({"zero_cost_verified": False}, "zero_cost_not_independently_verified"),
    ]
    for changes, expected in cases:
        source = _source()
        source["admission_record"].update(changes)
        registry = _registry(tmp_path / "registry.json", [source])
        row = _row("2026-11-01", "Alpha", "Beta")
        report, eligible = audit(_write_rows(tmp_path / "candidate.csv", [row]), registry,
                                 today=date(2026, 12, 7))
        assert eligible == []
        assert report["rejected_rows"][expected] == 1


def test_duplicate_observations_across_sources_count_once(tmp_path):
    first = _source("source-a")
    second = _source("source-b")
    registry = _registry(tmp_path / "registry.json", [first, second])
    rows = [
        _row("2026-11-01", "Alpha", "Beta", "source-a"),
        _row("2026-11-01", "Alpha", "Beta", "source-b"),
    ]
    report, eligible = audit(_write_rows(tmp_path / "candidate.csv", rows), registry,
                             today=date(2026, 12, 7))
    assert len(eligible) == 1
    assert report["candidate_observations_by_source"] == {"source-a": 1, "source-b": 1}
    assert report["non_overlapping_candidate_observations_by_source"] == {"source-a": 1}
    assert sum(report["non_overlapping_candidate_observations_by_source"].values()) == 1
    assert report["unique_candidate_fixtures"] == 1


def test_model_training_entrypoint_rejects_unadmitted_league_one_card_rows(tmp_path):
    registry = _registry(tmp_path / "registry.json", [
        _source("open_matchday", machine_learning_training=False,
                source_url="https://github.com/oladeeayo/open-matchday")
    ])
    row = _row("2026-11-01", "Alpha", "Beta", "open_matchday",
               cards_source_url="https://github.com/oladeeayo/open-matchday")
    source = _write_rows(tmp_path / "training.csv", [row])
    import pytest
    with pytest.raises(ValueError, match="source_does_not_permit_ml_training"):
        validate_league_one_cards_training_rows(source, registry)


def test_model_training_entrypoint_accepts_only_fully_admitted_league_one_card_rows(tmp_path):
    registry = _registry(tmp_path / "registry.json", [_source()])
    source = _write_rows(tmp_path / "training.csv", [
        _row("2026-11-01", "Alpha", "Beta")
    ])
    result = validate_league_one_cards_training_rows(source, registry)
    assert result["admitted_league_one_card_matches"] == 1


def test_model_training_entrypoint_rejects_incomplete_and_duplicate_card_rows(tmp_path):
    import pytest
    registry = _registry(tmp_path / "registry.json", [_source()])
    incomplete = _row("2026-11-01", "Alpha", "Beta", away_cards="")
    with pytest.raises(ValueError, match="incomplete card labels"):
        validate_league_one_cards_training_rows(
            _write_rows(tmp_path / "incomplete.csv", [incomplete]), registry
        )
    duplicate_rows = [
        _row("2026-11-01", "Alpha", "Beta"),
        _row("2026-11-01", "Alpha", "Beta"),
    ]
    with pytest.raises(ValueError, match="duplicate match identity"):
        validate_league_one_cards_training_rows(
            _write_rows(tmp_path / "duplicates.csv", duplicate_rows), registry
        )
