import pytest
from datetime import datetime

from scripts.build_kickoff_slips import build_report, candidate_rows, make_pair_tickets


def snapshot():
    return {
        "captured_at": "2026-12-06T17:10:00+01:00",
        "source_url": "https://www.sportybet.com/ng/lite",
        "fixtures": [
            {"id": "a", "home": "Home A", "away": "Away A", "kickoff": "2026-12-06T17:20:00+01:00", "status": "upcoming", "model_inputs": {"home_xg": 1.5, "away_xg": 1.1},
             "markets": [{"market_type": "total_goals", "selection": "Over", "line": 2.5, "odds": 2.9, "source": "SportyBet"}]},
            {"id": "b", "home": "Home B", "away": "Away B", "kickoff": "2026-12-06T17:30:00+01:00", "status": "scheduled", "model_inputs": {"home_xg": 1.6, "away_xg": 1.2},
             "markets": [{"market_type": "total_goals", "selection": "Under", "line": 3.5, "odds": 2.9, "source": "SportyBet"}]},
            {"id": "c", "home": "Home C", "away": "Away C", "kickoff": "2026-12-06T18:00:00+01:00", "status": "upcoming", "model_inputs": {"home_xg": 1.7, "away_xg": 1.1},
             "markets": [{"market_type": "total_goals", "selection": "Over", "line": 1.5, "odds": 3.1, "source": "SportyBet"}]},
        ],
    }


def test_cutoff_excludes_started_and_later_matches():
    now = datetime.fromisoformat("2026-12-06T17:15:00+01:00")
    report = build_report(snapshot(), now)
    assert report["windows"]["by_1730"]["eligible_selections"] == 2
    assert report["windows"]["by_1800"]["eligible_selections"] == 3
    assert report["windows"]["by_1730"]["proposals"]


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


def test_selection_odds_floor_is_2_80_and_hda_is_not_used():
    data = snapshot()
    data["fixtures"][0]["markets"].append(
        {"market_type": "match_result", "selection": "Home", "odds": 5.0, "line": None}
    )
    data["fixtures"][1]["markets"].append(
        {"market_type": "total_goals", "selection": "Under", "line": 3.5, "odds": 1.8}
    )
    rows = candidate_rows(data, datetime.fromisoformat("2026-12-06T17:15:00+01:00"))
    assert all(row["odds"] >= 2.8 for row in rows)
    assert all(row["market"].lower() != "match result" for row in rows)
