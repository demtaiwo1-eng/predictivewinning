from datetime import datetime, timedelta, timezone

from scripts.scan_non_result_markets import scan


class FootballOnlyModel:
    def predict(self, *args, **kwargs):
        raise AssertionError("A football model must never be called for another sport.")


def test_nonfootball_fixtures_are_never_scored_by_the_football_model():
    now = datetime.now(timezone.utc)
    kickoff = now + timedelta(hours=2)
    snapshot = {
        "source": "SportyBet public web feed",
        "captured_at": now.isoformat(),
        "fixture_count": 1,
        "fixtures": [{
            "sport_id": "sr:sport:2",
            "event_id": "sr:match:basketball-test",
            "home": "Basketball A",
            "away": "Basketball B",
            "league": "Euroleague",
            "kickoff_ms": int(kickoff.timestamp() * 1000),
            "kickoff": kickoff.isoformat(),
            "markets": [{
                "market_id": "18",
                "name": "Over/Under",
                "specifier": "total=165.5",
                "outcomes": [{
                    "outcome_id": "12",
                    "name": "Over 165.5",
                    "odds": 2.1,
                    "active": True,
                }],
            }],
        }],
    }
    result = scan(snapshot, FootballOnlyModel())
    assert result["approved_selection_count"] == 0
    assert result["approved_selections"] == []
    assert result["research_only_count"] == 0
    assert result["booking_code"] is None
