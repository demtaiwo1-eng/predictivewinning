from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from scripts.scan_non_result_markets import (
    la_liga_cards_source_rights_verified,
    scan,
)


class FakeModel:
    def __init__(self, competition):
        self.competition = competition

    def predict(self, league, home, away, country=None):
        return {
            "competition": self.competition,
            "market_gates": {
                "cards_over_2_5": {
                    "passed": True,
                    "test_matches": 50,
                    "calibration_matches": 30,
                    "reasons": [],
                }
            },
            "cards_over_2_5": 0.60,
        }


def _snapshot():
    now = datetime.now(timezone.utc)
    return {
        "source": "test",
        "captured_at": now.isoformat(),
        "fixture_count": 1,
        "fixtures": [{
            "sport_id": "sr:sport:1",
            "event_id": "event-1",
            "league": "La Liga",
            "country": "Spain",
            "home": "Home FC",
            "away": "Away FC",
            "kickoff_ms": int((now + timedelta(days=1)).timestamp() * 1000),
            "markets": [{
                "market_id": "market-cards",
                "name": "Total Cards",
                "specifier": "total=2.5",
                "outcomes": [{
                    "outcome_id": "over-2.5",
                    "name": "Over 2.5",
                    "active": True,
                    "odds": 3.0,
                }],
            }],
        }],
    }


def _verified_registry():
    permission_url = "https://provider.example/permission"
    return {
        "competition": "ESP_1_la-liga",
        "market": "cards_over_2_5",
        "sources": [{
            "source_id": "verified-provider",
            "rights_status": "verified_written_permission",
            "machine_learning_training": True,
            "derived_model_deployment": True,
            "competition": "ESP_1_la-liga",
            "market": "cards_over_2_5",
            "card_definition": "yellow_plus_red",
            "permission_evidence_url": permission_url,
            "source_url": "https://provider.example/cards",
            "license": "Written permission",
        }],
        "row_provider_mappings": {
            "fixturedl": {
                "cards_source_id": "verified-provider",
                "field_level_source_verified": True,
                "evidence_url": permission_url,
            }
        },
    }


def test_unverified_la_liga_card_source_blocks_even_if_model_gate_passes():
    report = scan(_snapshot(), FakeModel("ESP_1_la-liga"), source_registry={})
    assert report["approved_selection_count"] == 0
    assert report["research_only_count"] == 0
    assert report["rights_blocked_count"] == 1
    assert report["la_liga_cards_source_rights_verified"] is False
    assert "source rights are not verified" in report["rights_blocked_markets"][0]["blocked_reason"]


def test_verified_source_registry_allows_market_to_reach_unchanged_model_and_price_gates():
    registry = _verified_registry()
    assert la_liga_cards_source_rights_verified(registry) is True
    report = scan(_snapshot(), FakeModel("ESP_1_la-liga"), source_registry=registry)
    assert report["rights_blocked_count"] == 0
    assert report["la_liga_cards_source_rights_verified"] is True
    assert report["approved_selection_count"] == 1


def test_other_competition_cards_are_not_blocked_by_la_liga_source_gate():
    report = scan(_snapshot(), FakeModel("ENG_1_premier-league"), source_registry={})
    assert report["rights_blocked_count"] == 0
    assert report["approved_selection_count"] == 1



def test_checked_in_source_registry_keeps_la_liga_cards_disabled():
    registry = json.loads(Path("docs/la-liga-cards-source-registry.json").read_text(encoding="utf-8"))
    assert la_liga_cards_source_rights_verified(registry) is False
