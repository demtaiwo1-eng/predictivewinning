from scripts.sportybet_headless_worker import extract_code


def test_passive_observer_does_not_treat_labelled_page_text_as_generated_code():
    assert extract_code("Your Sharing Code: ABCD1234") is None


def test_passive_observer_does_not_treat_url_parameter_as_generated_code():
    assert extract_code("", "https://www.sportybet.com/ng/?shareCode=ABCD1234") is None


def test_passive_observer_does_not_guess_unlabelled_number():
    assert extract_code("Potential win 12345678") is None
