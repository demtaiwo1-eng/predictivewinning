import pytest

from predictivewinning.sportybet_sports import discover_sports, normalize_sport_catalog


def test_normalizes_explicit_provider_sport_ids_only():
    payload = {
        "bizCode": 10000,
        "data": {
            "sports": [
                {"sportId": "sr:sport:2", "sportName": "Basketball", "sportCode": "BASK"},
                {"id": "sr:sport:5", "name": "Tennis"},
                {"sportName": "No ID"},
                {"sportId": "sr:sport:2", "sportName": "Basketball"},
            ]
        },
    }
    rows = normalize_sport_catalog(payload, "/factsCenter/sportList")
    assert [row["sport_id"] for row in rows] == ["sr:sport:2", "sr:sport:5"]
    assert rows[0]["name"] == "Basketball"
    assert rows[0]["selection_ready"] is False
    assert rows[0]["source_endpoint"] == "/factsCenter/sportList"


def test_rejects_non_success_provider_envelope():
    with pytest.raises(ValueError, match="bizCode"):
        normalize_sport_catalog({"bizCode": 19003, "data": []}, "/factsCenter/sportList")


def test_does_not_invent_ids_from_names():
    rows = normalize_sport_catalog(
        {"bizCode": 10000, "data": [{"sportName": "Tennis"}]},
        "/factsCenter/sportList",
    )
    assert rows == []


def test_discovery_uses_ordered_catalogue_then_fallback():
    class Client:
        def __init__(self):
            self.calls = []

        def _request(self, endpoint):
            self.calls.append(endpoint)
            if endpoint.endswith("orderedSportList"):
                return {"bizCode": 10000, "data": []}
            return {"bizCode": 10000, "data": [
                {"sportId": "sr:sport:2", "sportName": "Basketball"}
            ]}

    client = Client()
    result = discover_sports(client)
    assert client.calls == [
        "/factsCenter/orderedSportList",
        "/factsCenter/sportList",
    ]
    assert result["sport_count"] == 1
    assert result["selection_ready_count"] == 0


def test_discovery_fails_closed_when_catalogue_unavailable():
    class Client:
        def _request(self, endpoint):
            raise RuntimeError("offline")

    result = discover_sports(Client())
    assert result["sports"] == []
    assert result["selection_ready_count"] == 0
    assert len(result["errors"]) == 2
