from datetime import datetime
from scripts.audit_api_football_qualified_odds import build_audit


def test_api_football_odds_audit_never_claims_bookability():
    snapshot = {
        "source": "API-Football documented pre-match odds API",
        "captured_at": "2026-12-07T20:00:00+00:00",
        "season": 2026,
        "coverage": [{"competition": "ITA_2_serie-b", "odds_coverage": True}],
        "fixtures": [],
        "booking_compatible": False,
        "betting_use_authorized": False,
        "limitations": ["not SportyBet"],
    }
    report = build_audit(snapshot, datetime.fromisoformat("2026-12-07T21:00:00+01:00"))
    assert report["qualified_research_selection_count"] == 0
    assert report["booking_compatible"] is False
    assert report["share_code_generation_enabled"] is True
    assert report["automatic_staking_enabled"] is False
    assert report["betting_use_authorized"] is False
    assert report["booking_code"] is None


def test_only_fresh_market_gated_positive_ev_prices_are_reported(tmp_path, monkeypatch):
    import json
    import scripts.build_kickoff_slips as slips

    class ApprovedModel:
        @classmethod
        def from_dict(cls, data):
            return cls()
        def predict(self, competition, home, away, country=None):
            return {
                "first_half_goals_over_0_5": 0.50,
                "home_first_half_goals_rate": 0.8,
                "away_first_half_goals_rate": 0.7,
                "market_gates": {"first_half_goals_over_0_5": {
                    "passed": True, "test_matches": 228, "calibration_matches": 230,
                    "brier": 0.14, "baseline_brier": 0.15,
                    "log_loss": 0.45, "baseline_log_loss": 0.48,
                    "ece": 0.04, "data_age_days": 5,
                }},
            }

    monkeypatch.setattr(slips, "IndependentEventModel", ApprovedModel)
    model_path = tmp_path / "model.json"
    model_path.write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setenv("INDEPENDENT_EVENT_MODEL_PATH", str(model_path))
    now = datetime.fromisoformat("2026-12-07T21:00:00+01:00")
    fresh = "2026-12-07T20:55:00+00:00"
    stale = "2026-12-07T15:00:00+00:00"
    snapshot = {
        "source": "API-Football documented pre-match odds API",
        "captured_at": "2026-12-07T20:55:00+00:00",
        "fixtures": [{
            "id": "api-football:777", "event_id": "api-football:777",
            "home": "Celtic", "away": "Hearts", "competition": "SCO_1_premiership",
            "country": "Scotland", "kickoff": "2026-12-08T15:00:00+00:00",
            "status": "upcoming", "markets": [
                {"market_type": "first_half_total_goals", "selection": "Over", "line": 0.5,
                 "odds": 3.1, "market_id": "42", "outcome_id": "Over 0.5",
                 "source_provider": "api-football", "source_bookmaker_id": 8,
                 "source_bookmaker": "Book A", "odds_last_update": fresh,
                 "booking_compatible": False},
                {"market_type": "first_half_total_goals", "selection": "Under", "line": 0.5,
                 "odds": 3.0, "market_id": "42", "outcome_id": "Under 0.5",
                 "source_provider": "api-football", "source_bookmaker_id": 8,
                 "source_bookmaker": "Book A", "odds_last_update": fresh,
                 "booking_compatible": False},
                {"market_type": "first_half_total_goals", "selection": "Over", "line": 1.5,
                 "odds": 3.2, "market_id": "43", "outcome_id": "Over 1.5",
                 "source_provider": "api-football", "source_bookmaker_id": 8,
                 "source_bookmaker": "Book A", "odds_last_update": stale,
                 "booking_compatible": False},
            ],
        }],
        "coverage": [{"competition": "SCO_1_premiership", "odds_coverage": True}],
        "betting_use_authorized": False,
    }
    report = build_audit(snapshot, now)
    assert report["qualified_research_selection_count"] == 2
    assert {row["selection"] for row in report["qualified_research_selections"]} == {"Over", "Under"}
    assert len(report["opposing_outcome_analysis"]) == 1
    assert report["opposing_outcome_analysis"][0]["both_sides_passed"] is True
    assert all(row["booking_compatible"] is False for row in report["qualified_research_selections"])
