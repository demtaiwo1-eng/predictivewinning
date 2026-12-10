from scripts.collect_multisport_fixtures import collect


class FakeClient:
    def __init__(self):
        self.calls = []

    def _request(self, path):
        self.calls.append(path)
        if "sr%3Asport%3A2" in path or "sr:sport:2" in path:
            return {
                "bizCode": 10000,
                "data": {"tournaments": [{
                    "name": "Euroleague", "categoryName": "International",
                    "events": [{
                        "eventId": "sr:match:bb-1",
                        "homeTeamName": "Team A", "awayTeamName": "Team B",
                        "estimateStartTime": 1796924700000,
                        "matchStatus": "Not start",
                        "markets": [{
                            "id": "18", "desc": "Over/Under", "specifier": "total=165.5",
                            "status": 0, "marketGuide": "Total points",
                            "outcomes": [{"id": "12", "desc": "Over 165.5", "odds": "2.10", "isActive": 1}],
                        }],
                    }],
                }]},
            }
        return {"bizCode": 10000, "data": {"tournaments": []}}


def test_collects_nonfootball_fixtures_but_keeps_them_research_only():
    snapshot = {
        "captured_at": "2026-12-08T15:45:41+00:00",
        "fixtures": [{
            "sport_id": "sr:sport:1", "event_id": "sr:match:football-1",
        }],
        "sport_catalogue": {"sports": [
            {"sport_id": "sr:sport:1", "name": "Football"},
            {"sport_id": "sr:sport:2", "name": "Basketball"},
            {"sport_id": "sr:sport:5", "name": "Tennis"},
        ]},
    }
    client = FakeClient()
    result = collect(client, snapshot, pause_seconds=0)
    assert result["football_fixture_count"] == 1
    assert result["multi_sport_fixture_count"] == 1
    assert result["fixture_count"] == 2
    row = result["fixtures"][1]
    assert row["sport_id"] == "sr:sport:2"
    assert row["markets"][0]["market_id"] == "18"
    assert row["markets"][0]["selection_ready"] is False
    assert row["selection_ready"] is False
    assert result["multi_sport_selection_ready_count"] == 0
    assert result["wager_placed"] is False
    assert len(client.calls) == 2


def test_does_not_duplicate_existing_event_ids():
    snapshot = {
        "captured_at": "2026-12-08T15:45:41+00:00",
        "fixtures": [{"sport_id": "sr:sport:2", "event_id": "sr:match:bb-1"}],
        "sport_catalogue": {"sports": [{"sport_id": "sr:sport:2", "name": "Basketball"}]},
    }
    result = collect(FakeClient(), snapshot, pause_seconds=0)
    assert result["multi_sport_fixture_count"] == 0
    assert result["fixture_count"] == 1


def test_ignores_events_outside_the_requested_window():
    snapshot = {
        "captured_at": "2026-12-08T15:45:41+00:00",
        "fixtures": [],
        "sport_catalogue": {"sports": [{"sport_id": "sr:sport:2", "name": "Basketball"}]},
    }
    class LateClient:
        def _request(self, path):
            return {"data": {"tournaments": [{"events": [{
                "eventId": "late", "homeTeamName": "A", "awayTeamName": "B",
                "estimateStartTime": 1800000000000, "markets": [],
            }]}]}}
    result = collect(LateClient(), snapshot, pause_seconds=0)
    assert result["multi_sport_fixture_count"] == 0

def test_rejects_timezone_naive_snapshot_timestamp():
    snapshot = {
        "captured_at": "2026-12-08T15:45:41",
        "fixtures": [],
        "sport_catalogue": {"sports": [{"sport_id": "sr:sport:2", "name": "Basketball"}]},
    }
    import pytest
    with pytest.raises(ValueError, match="explicit timezone"):
        collect(FakeClient(), snapshot, pause_seconds=0)


def test_rejects_mismatched_provider_sport_identity():
    snapshot = {
        "captured_at": "2026-12-08T15:45:41+00:00",
        "fixtures": [],
        "sport_catalogue": {"sports": [{"sport_id": "sr:sport:2", "name": "Basketball"}]},
    }
    class WrongSportClient:
        def _request(self, path):
            return {"bizCode": 10000, "data": {"tournaments": [{
                "events": [{
                    "eventId": "wrong-sport", "homeTeamName": "A", "awayTeamName": "B",
                    "estimateStartTime": 1796924700000,
                    "sport": {"id": "sr:sport:5"},
                    "markets": [],
                }],
            }]}}
    result = collect(WrongSportClient(), snapshot, pause_seconds=0)
    assert result["multi_sport_fixture_count"] == 0

def test_rate_limit_stops_further_requests_and_marks_remaining_sports_deferred():
    class RateLimitError(Exception):
        upstream_code = "19411"

    class RateLimitedClient:
        def __init__(self):
            self.calls = []

        def _request(self, path):
            self.calls.append(path)
            if "sr%3Asport%3A5" in path:
                raise RateLimitError("Rate limit exceeded")
            return {"bizCode": 10000, "data": {"tournaments": []}}

    snapshot = {
        "captured_at": "2026-12-08T15:45:41+00:00",
        "fixtures": [],
        "sport_catalogue": {"sports": [
            {"sport_id": "sr:sport:2", "name": "Basketball"},
            {"sport_id": "sr:sport:5", "name": "Tennis"},
            {"sport_id": "sr:sport:3", "name": "Baseball"},
        ]},
    }
    client = RateLimitedClient()
    result = collect(client, snapshot, pause_seconds=0)
    assert len(client.calls) == 2
    assert result["multi_sport_rate_limited"] is True
    assert [x["status"] for x in result["multi_sport_coverage"]] == [
        "no_upcoming_fixtures", "rate_limited", "deferred_rate_limit"
    ]

def test_rotates_a_bounded_sport_subset_and_marks_other_sports_deferred():
    class RecordingClient:
        def __init__(self):
            self.calls = []

        def _request(self, path):
            self.calls.append(path)
            return {"bizCode": 10000, "data": {"tournaments": []}}

    snapshot = {
        "captured_at": "2026-12-08T15:45:41+00:00",
        "fixtures": [],
        "sport_catalogue": {"sports": [
            {"sport_id": "sr:sport:2", "name": "Basketball"},
            {"sport_id": "sr:sport:5", "name": "Tennis"},
            {"sport_id": "sr:sport:3", "name": "Baseball"},
        ]},
    }
    client = RecordingClient()
    result = collect(client, snapshot, pause_seconds=0, max_sports=1, sport_offset=1)
    assert len(client.calls) == 1
    assert "sr%3Asport%3A5" in client.calls[0]
    assert [x["status"] for x in result["multi_sport_coverage"]] == [
        "deferred_rotation", "no_upcoming_fixtures", "deferred_rotation"
    ]
