from datetime import datetime, timezone

import app as webapp


def valid_offer(**overrides):
    payload = {
        "provider": "SportyBet",
        "ticket_id": "USER-REF-4821",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "cashout_offer": 50,
        "potential_return": 200,
        "joint_remaining_probability": 0.4,
        "probabilities_independently_validated": True,
        "probability_source": "independent validation report REF-77",
    }
    payload.update(overrides)
    return payload


def test_cashout_assessment_accepts_user_supplied_offer_read_only():
    response = webapp.app.test_client().post(
        "/api/cashout-assessment", json=valid_offer()
    )
    result = response.get_json()
    assert response.status_code == 200
    assert result["status"] == "evaluated_read_only"
    assert result["cashout_offer"] == 50
    assert result["estimated_hold_value"] == 80
    assert result["provider_offer_verified_by_adapter"] is False
    assert result["automatic_cashout"] is False
    assert result["cashout_executed"] is False
    assert result["wager_placed"] is False


def test_cashout_assessment_supports_independent_per_leg_inputs():
    payload = valid_offer()
    payload.pop("joint_remaining_probability")
    payload["remaining_leg_probabilities"] = [0.8, 0.5]
    payload["remaining_legs_independent"] = True
    response = webapp.app.test_client().post("/api/cashout-assessment", json=payload)
    assert response.status_code == 200
    assert response.get_json()["joint_remaining_probability"] == 0.4


def test_cashout_assessment_rejects_stale_offer():
    response = webapp.app.test_client().post(
        "/api/cashout-assessment",
        json=valid_offer(observed_at="2020-01-01T00:00:00+00:00"),
    )
    assert response.status_code == 400
    assert "stale" in response.get_json()["error"].lower()


def test_cashout_assessment_rejects_unvalidated_probability_evidence():
    response = webapp.app.test_client().post(
        "/api/cashout-assessment",
        json=valid_offer(probabilities_independently_validated=False),
    )
    assert response.status_code == 400
    assert "independently validated" in response.get_json()["error"].lower()


def test_cashout_assessment_rejects_non_object_payload():
    response = webapp.app.test_client().post(
        "/api/cashout-assessment", data='["not", "an", "object"]',
        content_type="application/json",
    )
    assert response.status_code == 400


def test_dashboard_exposes_read_only_cashout_assessment_workflow():
    response = webapp.app.test_client().get("/dashboard")
    assert response.status_code == 200
    page = response.data.decode("utf-8")
    assert 'id="cashoutForm"' in page
    assert 'id="cashoutObservedAt"' in page
    assert 'id="cashoutOffer"' in page
    assert "/api/cashout-assessment" in page
    assert "Cashout executed: no" in page
    assert "No cashout is accepted" in page



def test_cashout_assessment_rejects_any_execution_request():
    response = webapp.app.test_client().post(
        "/api/cashout-assessment", json=valid_offer(accept_cashout=True)
    )
    assert response.status_code == 400
    assert "assessment-only" in response.get_json()["error"]
