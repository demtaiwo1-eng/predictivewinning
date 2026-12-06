import pytest
from datetime import datetime
from zoneinfo import ZoneInfo

from scripts.build_kickoff_slips import build_report, candidate_rows, make_pair_tickets

TZ = ZoneInfo("Africa/Lagos")


def snapshot():
    return {
        "captured_at": "2026-12-06T17:10:00+01:00",
        "source_url": "https://www.sportybet.com/ng/lite",
        "fixtures": [
            {"id": "a", "home": "Home A", "away": "Away A", "kickoff": "2026-12-06T17:20:00+01:00", "status": "upcoming",
             "markets": [{"market": "Double chance", "selection": "Home or draw", "odds": 1.4, "probability": 0.78, "source": "SportyBet"}]},
            {"id": "b", "home": "Home B", "away": "Away B", "kickoff": "2026-12-06T17:30:00+01:00", "status": "scheduled",
             "markets": [{"market": "Under 4.5", "selection": "Under 4.5", "odds": 1.2, "probability": 0.9, "source": "SportyBet"}]},
            {"id": "c", "home": "Home C", "away": "Away C", "kickoff": "2026-12-06T18:00:00+01:00", "status": "upcoming",
             "markets": [{"market": "Over 1.5", "selection": "Over 1.5", "odds": 1.5, "probability": 0.75, "source": "SportyBet"}]},
        ],
    }


def test_cutoff_excludes_started_and_later_matches():
    now = datetime.fromisoformat("2026-12-06T17:15:00+01:00")
    report = build_report(snapshot(), now)
    assert report["windows"]["by_1730"]["eligible_selections"] == 2
    assert report["windows"]["by_1800"]["eligible_selections"] == 3
    assert report["windows"]["by_1730"]["proposals"]


def test_no_fake_booking_code_is_ever_returned():
    now = datetime.fromisoformat("2026-12-06T17:15:00+01:00")
    report = build_report(snapshot(), now)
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
        {"fixture_id": "same", "odds": 1.4, "edge": .1},
        {"fixture_id": "same", "odds": 1.5, "edge": .2},
    ]
    assert make_pair_tickets(rows) == []
