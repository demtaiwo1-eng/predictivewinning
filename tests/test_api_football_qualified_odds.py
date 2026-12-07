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
