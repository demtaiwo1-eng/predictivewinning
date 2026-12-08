from scripts.sportybet_headless_worker import extract_code


def test_extracts_labelled_sharing_code():
    assert extract_code("Your Sharing Code: ABCD1234") == "ABCD1234"


def test_extracts_share_code_url_parameter():
    assert extract_code("", "https://www.sportybet.com/ng/?shareCode=ABCD1234") == "ABCD1234"


def test_does_not_guess_unlabelled_number():
    assert extract_code("Potential win 12345678") is None
