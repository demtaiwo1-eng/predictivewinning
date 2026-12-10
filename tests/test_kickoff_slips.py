import json
from datetime import timedelta
import pytest
from datetime import datetime

from scripts.build_kickoff_slips import build_report, candidate_rows, make_pair_tickets
from predictivewinning.independent_event_model import IndependentEventModel


def snapshot():
    return {
        "captured_at": "2026-12-06T17:10:00+01:00",
        "source_url": "https://www.sportybet.com/ng/lite",
        "fixtures": [
            {"id": "a", "home": "Home A", "away": "Away A", "kickoff": "2026-12-06T17:20:00+01:00", "status": "upcoming", "model_inputs": {"home_xg": 1.5, "away_xg": 1.1},
             "event_id": "sporty-event-a", "markets": [{"market_type": "total_goals", "selection": "Over", "line": 2.5, "odds": 2.9, "source": "SportyBet", "market_id": "tg-a", "specifier": "total=2.5", "outcome_id": "over-a"}]},
            {"id": "b", "home": "Home B", "away": "Away B", "kickoff": "2026-12-06T17:30:00+01:00", "status": "scheduled", "model_inputs": {"home_xg": 1.6, "away_xg": 1.2},
             "event_id": "sporty-event-b", "markets": [{"market_type": "total_goals", "selection": "Under", "line": 3.5, "odds": 2.9, "source": "SportyBet", "market_id": "tg-b", "specifier": "total=3.5", "outcome_id": "under-b"}]},
            {"id": "c", "home": "Home C", "away": "Away C", "kickoff": "2026-12-06T18:00:00+01:00", "status": "upcoming", "model_inputs": {"home_xg": 1.7, "away_xg": 1.1},
             "event_id": "sporty-event-c", "markets": [{"market_type": "total_goals", "selection": "Over", "line": 1.5, "odds": 3.1, "source": "SportyBet", "market_id": "tg-c", "specifier": "total=1.5", "outcome_id": "over-c"}]},
        ],
    }


def test_cutoff_excludes_started_and_later_matches():
    now = datetime.fromisoformat("2026-12-06T17:15:00+01:00")
    report = build_report(snapshot(), now)
    assert report["windows"]["by_1730"]["eligible_selections"] == 2
    assert report["windows"]["by_1800"]["eligible_selections"] == 3
    assert report["windows"]["by_1730"]["proposals"]



def test_missing_provider_identity_is_never_booking_compatible():
    data = snapshot()
    data["fixtures"][0]["markets"][0].pop("market_id")
    data["fixtures"][0]["markets"][0].pop("specifier")
    data["fixtures"][0]["markets"][0].pop("outcome_id")
    rows = candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    assert all(row["fixture_id"] != "a" for row in rows)
    report = build_report(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    for window in report["windows"].values():
        for ticket in window["proposals"]:
            for leg in ticket["legs"]:
                assert leg["event_id"] and leg["market_id"] and leg["specifier"] and leg["outcome_id"]
                assert leg["source_provider"] == "sportybet"
                assert leg["booking_compatible"] is True

def test_no_fake_booking_code_is_ever_returned():
    report = build_report(snapshot(), datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    for window in report["windows"].values():
        for ticket in window["proposals"]:
            assert ticket["sportybet_booking_code"] is None


def test_stale_snapshot_rejected():
    data = snapshot()
    data["captured_at"] = "2026-12-06T16:00:00+01:00"
    with pytest.raises(ValueError, match="not fresh"):
        candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))


def test_same_fixture_cannot_fill_both_legs():
    rows = [
        {"fixture_id": "same", "odds": 3.0, "edge": .1, "estimated_ev": .3},
        {"fixture_id": "same", "odds": 3.2, "edge": .2, "estimated_ev": .5},
    ]
    assert make_pair_tickets(rows) == []


def test_selection_odds_range_is_2_00_to_4_00_and_hda_is_not_used():
    data = snapshot()
    data["fixtures"][0]["markets"].append(
        {"market_type": "match_result", "selection": "Home", "odds": 5.0, "line": None}
    )
    data["fixtures"][1]["markets"].append(
        {"market_type": "total_goals", "selection": "Under", "line": 3.5, "odds": 1.8}
    )
    rows = candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    assert all(2.0 <= row["odds"] <= 4.0 for row in rows)
    assert all(row["market"].lower() != "match result" for row in rows)


def test_shortlist_enriches_fixtures_from_server_side_event_model(tmp_path, monkeypatch):
    model = IndependentEventModel()
    start = datetime(2024, 1, 1)
    for i in range(120):
        model.update({
            "date": start + timedelta(days=i), "competition": "League A",
            "home_team": "Alpha" if i % 2 == 0 else "Beta",
            "away_team": "Beta" if i % 2 == 0 else "Alpha",
            "home_corners": float(5 + i % 3), "away_corners": float(4 + i % 2),
            "home_cards": float(1 + i % 2), "away_cards": float(1 + i % 3),
            "half_time_home_goals": float(i % 2), "half_time_away_goals": float((i + 1) % 2),
        })
    artifact = tmp_path / "event-model.json"
    artifact.write_text(json.dumps(model.to_dict()), encoding="utf-8")
    monkeypatch.setenv("INDEPENDENT_EVENT_MODEL_PATH", str(artifact))
    data = {
        "captured_at": "2026-12-06T17:10:00+01:00",
        "fixtures": [{
            "event_id": "sporty-event-1", "competition": "League A",
            "home": "Alpha", "away": "Beta",
            "kickoff": "2026-12-06T17:25:00+01:00", "status": "upcoming",
            "markets": [{"market_type": "total_corners", "selection": "Over",
                         "line": 8.5, "odds": 3.0, "market_id": "corners",
                         "outcome_id": "over", "specifier": "total=8.5", "source": "SportyBet"}],
        }],
    }
    rows = candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    assert rows
    assert rows[0]["event_id"] == "sporty-event-1"
    assert rows[0]["market_id"] == "corners"
    assert rows[0]["model_probability"] > 0


def test_raw_sportybet_feed_requires_exact_passed_market_gate(tmp_path, monkeypatch):
    class ApprovedModel:
        @classmethod
        def from_dict(cls, data): return cls()
        def predict(self, competition, home, away, country=None):
            return {
                "first_half_goals_over_1_5": 0.42,
                "home_first_half_goals_rate": 0.7,
                "away_first_half_goals_rate": 0.6,
                "market_gates": {"first_half_goals_over_1_5": {
                    "passed": True, "test_matches": 228, "calibration_matches": 230,
                    "brier": 0.20, "baseline_brier": 0.23,
                    "log_loss": 0.60, "baseline_log_loss": 0.65,
                    "ece": 0.03, "data_age_days": 5,
                }},
            }
    import scripts.build_kickoff_slips as module
    monkeypatch.setattr(module, "IndependentEventModel", ApprovedModel)
    artifact = tmp_path / "model.json"; artifact.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("INDEPENDENT_EVENT_MODEL_PATH", str(artifact))
    data = {"captured_at": "2026-12-06T17:10:00+01:00", "fixtures": [{
        "event_id": "sporty-1", "home": "Home A", "away": "Away A",
        "league": "Premiership", "country": "Scotland",
        "kickoff": "2026-12-06T17:25:00+01:00", "status": "not start",
        "markets": [{"market_id": "exact-market", "name": "1st Half - Total Goals",
            "specifier": "total=1.5", "status": "0",
            "outcomes": [{"outcome_id": "exact-outcome", "name": "Over 1.5",
                "odds": 2.90, "active": True}]}],
    }]}
    rows = module.candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    assert len(rows) == 1
    assert rows[0]["market_id"] == "exact-market"
    assert rows[0]["outcome_id"] == "exact-outcome"
    assert rows[0]["model_validation"]["passed"] is True
    assert rows[0]["model_market_key"] == "first_half_goals_over_1_5"
    assert rows[0]["source_provider"] == "sportybet"
    assert rows[0]["booking_compatible"] is True


def test_raw_sportybet_feed_blocks_market_without_passed_gate(tmp_path, monkeypatch):
    class BlockedModel:
        @classmethod
        def from_dict(cls, data): return cls()
        def predict(self, competition, home, away, country=None):
            return {"first_half_goals_over_1_5": 0.42, "home_first_half_goals_rate": 0.7,
                    "away_first_half_goals_rate": 0.6,
                    "market_gates": {"first_half_goals_over_1_5": {"passed": False}}}
    import scripts.build_kickoff_slips as module
    monkeypatch.setattr(module, "IndependentEventModel", BlockedModel)
    artifact = tmp_path / "model.json"; artifact.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("INDEPENDENT_EVENT_MODEL_PATH", str(artifact))
    data = {"captured_at": "2026-12-06T17:10:00+01:00", "fixtures": [{
        "event_id": "sporty-2", "home": "Home A", "away": "Away A",
        "league": "Premiership", "country": "Scotland",
        "kickoff": "2026-12-06T17:25:00+01:00", "status": "not start",
        "markets": [{"market_id": "exact-market", "name": "1st Half - Total Goals",
            "specifier": "total=1.5", "status": "0",
            "outcomes": [{"outcome_id": "exact-outcome", "name": "Over 1.5",
                "odds": 3.0, "active": True}]}],
    }]}
    assert module.candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00")) == []
