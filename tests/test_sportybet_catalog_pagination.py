import predictivewinning.sportybet as sportybet


def test_get_fixtures_paginates_and_deduplicates_provider_events():
    client = sportybet.SportyBetClient()
    calls = []

    def response(path, method="GET", payload=None, retries=2):
        calls.append(path)
        page = int(path.split("pageNum=")[1].split("&")[0])
        if page == 1:
            events = [
                {"eventId": "same", "homeTeamName": "A", "awayTeamName": "B",
                 "estimateStartTime": 2000000000000, "matchStatus": "not start", "markets": []},
                {"eventId": "other", "homeTeamName": "C", "awayTeamName": "D",
                 "estimateStartTime": 2000000000000, "matchStatus": "not start", "markets": []},
            ] + [
                {"eventId": f"page-one-{i}", "homeTeamName": "E", "awayTeamName": "F",
                 "estimateStartTime": 2000000000000, "matchStatus": "not start", "markets": []}
                for i in range(18)
            ]
        else:
            events = [
                {"eventId": "same", "homeTeamName": "A", "awayTeamName": "B",
                 "estimateStartTime": 2000000000000, "matchStatus": "not start", "markets": []}
            ]
        return {"data": {"tournaments": [{"name": "League", "categoryName": "Country",
                                           "events": events}]}}

    client._request = response
    result = client.get_fixtures(timeline_hours=720, max_pages=100, page_size=20)
    assert result["fixture_count"] == 20
    assert result["pages_fetched"] == 2
    assert result["coverage_scope"].startswith("all football competitions")
    assert "pageSize=20" in calls[0]
    assert "pageNum=2" in calls[1]


def test_get_fixtures_reports_when_page_cap_may_truncate_catalogue():
    client = sportybet.SportyBetClient()
    calls = []

    def response(path, method="GET", payload=None, retries=2):
        calls.append(path)
        events = [
            {"eventId": f"event-{len(calls)}-{i}", "homeTeamName": "A", "awayTeamName": "B",
             "estimateStartTime": 2000000000000, "matchStatus": "not start", "markets": []}
            for i in range(20)
        ]
        return {"data": {"tournaments": [{"name": "League", "categoryName": "Country",
                                           "events": events}]}}

    client._request = response
    result = client.get_fixtures(max_pages=2, page_size=20)
    assert len(calls) == 2
    assert result["pagination_may_be_truncated"] is True
