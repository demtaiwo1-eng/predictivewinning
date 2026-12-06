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
