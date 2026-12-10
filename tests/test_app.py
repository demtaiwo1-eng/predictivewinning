import app as webapp


def test_health_endpoint():
    response = webapp.app.test_client().get("/health")
    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_status_endpoint_reports_fail_closed_first5_state():
    response = webapp.app.test_client().get("/api/status")
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["booking_mode"].startswith("manual SportyBet")
    assert isinstance(payload["first5_live_eligible_competitions"], list)


def test_oversized_request_is_rejected():
    client = webapp.app.test_client()
    response = client.post("/api/kickoff-shortlists", data=b"x" * (5 * 1024 * 1024 + 1),
                           content_type="application/json")
    assert response.status_code == 413


def test_live_prediction_feed_returns_empty_state_when_not_generated(monkeypatch, tmp_path):
    monkeypatch.setenv("PREDICTION_FEED_PATH", str(tmp_path / "missing.json"))
    response = webapp.app.test_client().get("/api/predictions")
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["available"] is False
    assert payload["predictions"] == []


def test_live_prediction_feed_serves_generated_report(monkeypatch, tmp_path):
    import json
    feed = tmp_path / "predictions.json"
    feed.write_text(json.dumps({
        "generated_at": "2026-12-07T12:00:00+00:00",
        "prediction_count": 1,
        "status_counts": {"validation_pending": 1},
        "predictions": [{"home_team": "Alpha", "away_team": "Beta",
                         "validation_status": "validation_pending"}],
    }), encoding="utf-8")
    monkeypatch.setenv("PREDICTION_FEED_PATH", str(feed))
    response = webapp.app.test_client().get("/api/predictions")
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["available"] is True
    assert payload["predictions"][0]["home_team"] == "Alpha"


def test_dashboard_fails_closed_on_stale_market_data_and_derives_upcoming_fixtures():
    response = webapp.app.test_client().get("/dashboard")
    assert response.status_code == 200
    assert b"marketFeedFresh" in response.data
    assert b"STALE MARKET FEED" in response.data
    assert b"inferredFixtures" in response.data
    assert b"Historical market snapshot" in response.data


def test_application_dashboard_is_separate_from_public_landing_page():
    client = webapp.app.test_client()
    dashboard = client.get("/dashboard")
    landing = client.get("/")
    assert dashboard.status_code == 200
    assert b"SPORTYBET BOOKING CODE" in dashboard.data
    assert landing.status_code == 200
    assert b"Live market research feed" not in landing.data



def test_public_code_hub_endpoint_returns_empty_state_when_not_captured(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTYBET_CODE_HUB_PATH", str(tmp_path / "missing.json"))
    response = webapp.app.test_client().get("/api/community-code-hub")
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["available"] is False
    assert payload["cards"] == []


def test_public_code_hub_endpoint_serves_research_only_cards(monkeypatch, tmp_path):
    import json
    feed = tmp_path / "code-hub.json"
    feed.write_text(json.dumps({
        "status": "captured",
        "source": "SportyBet public Code Hub",
        "card_count": 1,
        "cards": [{
            "booking_code": "ABC123",
            "fold_count": 3,
            "provider_reported_correct_count": 2,
            "provider_reported_settled_count": 3,
            "stake_status": "unknown",
            "placed_bet_verified": False
        }]
    }), encoding="utf-8")
    monkeypatch.setenv("SPORTYBET_CODE_HUB_PATH", str(feed))
    response = webapp.app.test_client().get("/api/community-code-hub")
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["available"] is True
    assert payload["cards"][0]["booking_code"] == "ABC123"
    assert payload["cards"][0]["stake_status"] == "unknown"
    assert payload["cards"][0]["placed_bet_verified"] is False
