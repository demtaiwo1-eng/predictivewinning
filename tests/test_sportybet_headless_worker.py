from scripts.sportybet_headless_worker import extract_code


def test_extracts_code_only_from_successful_sportybet_share_response():
    response = {"bizCode": 10000, "data": {"shareCode": "ABCD1234"}}
    assert extract_code(response, "/orders/share", 200) == "ABCD1234"


def test_does_not_treat_generic_homepage_copy_as_a_booking_code():
    assert extract_code("A booking code enables one to transfer a betslip") is None


def test_does_not_treat_url_query_parameter_as_a_generated_code():
    assert extract_code(None, "https://www.sportybet.com/ng/?shareCode=ABCD1234", 200) is None


def test_rejects_code_from_any_route_other_than_actual_share_endpoint():
    response = {"bizCode": 10000, "data": {"shareCode": "ABCD1234"}}
    assert extract_code(response, "/factsCenter/pcUpcomingEvents", 200) is None


def test_rejects_non_successful_or_malformed_share_responses():
    assert extract_code({"bizCode": 50000, "data": {"shareCode": "ABCD1234"}}, "/orders/share", 200) is None
    assert extract_code({"bizCode": 10000, "data": {"shareCode": "ABCD"}}, "/orders/share", 200) is None
    assert extract_code({"bizCode": 10000, "data": {"shareCode": "ABCD1234"}}, "/orders/share", 403) is None
