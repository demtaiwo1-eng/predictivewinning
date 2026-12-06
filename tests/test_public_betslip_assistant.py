from scripts.public_betslip_assistant import extract_code


def test_extracts_sportybet_sharing_code_label():
    assert extract_code("Betslip\nSharing Code TCESD0") == "TCESD0"


def test_extracts_code_from_sportybet_share_url():
    assert extract_code("", "https://www.sportybet.com/ng/?shareCode=BCCAKVQE") == "BCCAKVQE"


def test_does_not_treat_unlabelled_random_text_as_booking_code():
    assert extract_code("Potential Win 123456 Place Bet") is None


def test_rejects_wrong_length_code():
    assert extract_code("Sharing Code ABC12") is None
