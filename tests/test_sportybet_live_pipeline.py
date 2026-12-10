from predictivewinning.sportybet import validate_and_book

def fixture():
    return {"sport_id":"sr:sport:1","event_id":"sr:match:123","home":"Alpha","away":"Beta",
        "kickoff_ms":2_000_000_000_000,"kickoff":"2033-05-18T03:33:20+00:00","status":"not start",
        "markets":[{"market_id":"18","name":"Over/Under","specifier":"total=2.5","status":"0",
        "outcomes":[{"outcome_id":"12","name":"Over 2.5","odds":3.1,"active":True},
                    {"outcome_id":"13","name":"Under 2.5","odds":1.7,"active":True}]},
        {"market_id":"18","name":"Over/Under","specifier":"total=3.5","status":"0",
         "outcomes":[{"outcome_id":"12","name":"Over 3.5","odds":2.9,"active":True}]}]}

class FakeClient:
    def __init__(self): self.calls=0; self.fetch_kwargs=None
    def get_fixtures(self,**kwargs):
        self.fetch_kwargs=kwargs
        return {"fixtures":[fixture()]}
    def create_share_code(self,selections):
        self.calls+=1
        return {"booking_code":"ABC123","returned_outcomes":[1],"unavailable_outcomes":[],
                "status":"sportybet_share_code_created","wager_placed":False}

def leg(**kwargs):
    value={"sport_id":"sr:sport:1","event_id":"sr:match:123","market_id":"18","specifier":"total=2.5",
           "outcome_id":"12","source_provider":"sportybet","booking_compatible":True,"model_probability":0.4,"model_market_key":"corners_over_8_5",
           "model_validation":{"passed":True,"sport_id":"sr:sport:1","market_key":"corners_over_8_5","test_matches":80,
             "calibration_matches":40,"brier":0.12,"baseline_brier":0.18,
             "log_loss":0.38,"baseline_log_loss":0.52,"ece":0.03,"data_age_days":2}}
    value.update(kwargs)
    return value

def test_creates_non_staking_share_code_after_validation():
    c=FakeClient(); r=validate_and_book(c,[leg()])
    assert r["booking_code"]=="ABC123" and r["wager_placed"] is False and c.calls==1
    assert c.fetch_kwargs == {"timeline_hours":168,"max_pages":100}

def test_missing_model_probability_fails_closed():
    c=FakeClient(); r=validate_and_book(c,[leg(model_probability=None)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_below_minimum_odds_fails_closed():
    c=FakeClient(); r=validate_and_book(c,[leg(outcome_id="13",model_probability=0.8)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_result_market_is_rejected():
    c=FakeClient(); r=validate_and_book(c,[leg(market_id="1")])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_duplicate_leg_is_rejected():
    c=FakeClient(); r=validate_and_book(c,[leg(),leg()])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_missing_market_validation_gate_fails_closed():
    c=FakeClient(); r=validate_and_book(c,[leg(model_validation=None)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_market_validation_that_does_not_beat_baseline_fails_closed():
    evidence={"passed":True,"market_key":"corners_over_8_5","test_matches":80,
      "calibration_matches":40,"brier":0.20,"baseline_brier":0.18,
      "log_loss":0.38,"baseline_log_loss":0.52,"ece":0.03,"data_age_days":2}
    c=FakeClient(); r=validate_and_book(c,[leg(model_validation=evidence)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_non_finite_validation_metrics_fail_closed():
    evidence={"passed":True,"market_key":"corners_over_8_5","test_matches":80,
      "calibration_matches":40,"brier":float("nan"),"baseline_brier":0.18,
      "log_loss":0.38,"baseline_log_loss":0.52,"ece":0.03,"data_age_days":2}
    c=FakeClient(); r=validate_and_book(c,[leg(model_validation=evidence)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_ambiguous_market_without_exact_specifier_fails_closed():
    c=FakeClient(); r=validate_and_book(c,[leg(specifier=None)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0


def test_cross_sport_selection_is_rejected_before_share_request():
    c=FakeClient(); r=validate_and_book(c,[leg(sport_id="sr:sport:2")])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0

def test_model_evidence_for_different_sport_is_rejected():
    evidence=leg()["model_validation"]
    evidence["sport_id"]="sr:sport:2"
    c=FakeClient(); r=validate_and_book(c,[leg(model_validation=evidence)])
    assert r["status"]=="validation_failed_no_booking_created" and c.calls==0
