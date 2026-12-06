from predictivewinning.sportybet import validate_and_book

def fixture():
    return {"event_id":"sr:match:123","home":"Alpha","away":"Beta",
        "kickoff_ms":2_000_000_000_000,"kickoff":"2033-05-18T03:33:20+00:00",
        "markets":[{"market_id":"18","name":"Over/Under","specifier":"total=2.5",
        "outcomes":[{"outcome_id":"12","name":"Over 2.5","odds":3.1,"active":True},
                    {"outcome_id":"13","name":"Under 2.5","odds":1.7,"active":True}]}]}

class FakeClient:
    def __init__(self): self.calls=0
    def get_fixtures(self,**kwargs): return {"fixtures":[fixture()]}
    def create_share_code(self,selections):
        self.calls+=1
        return {"booking_code":"ABC123","returned_outcomes":[1],"unavailable_outcomes":[],
                "status":"sportybet_share_code_created","wager_placed":False}

def leg(**kwargs):
    value={"event_id":"sr:match:123","market_id":"18","specifier":"total=2.5",
           "outcome_id":"12","model_probability":0.4}
    value.update(kwargs)
    return value

def test_creates_non_staking_share_code_after_validation():
    c=FakeClient(); r=validate_and_book(c,[leg()])
    assert r["booking_code"]=="ABC123" and r["wager_placed"] is False and c.calls==1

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
