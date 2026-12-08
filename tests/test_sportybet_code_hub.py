from scripts.sportybet_code_hub import append_history, parse_code_hub_text

def test_parses_recommended_code_cards_and_provider_correct_count():
    text = """
    Code Hub
    Recommended Football Codes
    TX3Z6J 599
    Folds: 17
    Odds: 10K
    Home
    @1.19
    |
    1X2
    Villarreal vs Sabah Masazir
    Y9SEH7 1011
    Correct: 27 of 28
    Odds: 247.70
    Away
    @2.38
    |
    1X2
    Viking FK vs Feyenoord
    """
    result = parse_code_hub_text(text, captured_at="2026-12-08T08:00:00+00:00")
    assert result["status"] == "captured"
    assert result["card_count"] == 2
    first, second = result["cards"]
    assert first["booking_code"] == "TX3Z6J"
    assert first["fold_count"] == 17
    assert first["displayed_combined_odds"] == 10000
    assert first["price_observations"][0]["displayed_decimal_price"] == 1.19
    assert second["provider_reported_correct_count"] == 27
    assert second["provider_reported_settled_count"] == 28
    assert second["provider_reported_correct_rate"] == 27 / 28
    assert second["stake_status"] == "unknown"
    assert second["placed_bet_verified"] is False

def test_missing_code_hub_section_fails_closed():
    result = parse_code_hub_text("SportyBet Home\nNo codes today")
    assert result["status"] == "code_hub_section_not_found"
    assert result["cards"] == []

def test_does_not_treat_random_six_character_token_as_a_code_card():
    result = parse_code_hub_text("Recommended Football Codes\nABC123\nSome unrelated text")
    assert result["status"] == "no_public_code_cards_found"
    assert result["card_count"] == 0

def test_history_deduplicates_identical_snapshots(tmp_path):
    path = tmp_path / "history.jsonl"
    one = parse_code_hub_text("Recommended Football Codes\nABC123\nFolds: 2\nOdds: 4.50",
                              captured_at="2026-12-08T08:00:00+00:00")
    two = parse_code_hub_text("Recommended Football Codes\nABC123\nFolds: 2\nOdds: 4.50",
                              captured_at="2026-12-08T09:00:00+00:00")
    assert append_history(path, one) is True
    assert append_history(path, two) is False
    assert len(path.read_text().splitlines()) == 1

def test_changed_code_hub_snapshot_is_appended(tmp_path):
    path = tmp_path / "history.jsonl"
    one = parse_code_hub_text("Recommended Football Codes\nABC123\nFolds: 2\nOdds: 4.50")
    two = parse_code_hub_text("Recommended Football Codes\nXYZ789\nFolds: 3\nOdds: 7.50")
    assert append_history(path, one) is True
    assert append_history(path, two) is True
    assert len(path.read_text().splitlines()) == 2


def test_parses_actual_featured_code_hub_card_layout_without_usernames():
    text = """
    Code Hub
    Load a code or choose one from the feed.
    All
    Football
    Basketball
    modsmith
    2.9KFollowers
    Follow
    TZGC9R
    Folds10
    Odds
    Share
    Add to Betslip
    """
    result = parse_code_hub_text(text)
    assert result["status"] == "captured"
    assert result["card_count"] == 1
    card = result["cards"][0]
    assert card["booking_code"] == "TZGC9R"
    assert card["fold_count"] == 10
    assert "modsmith" not in card["raw_card_text"]
    assert card["stake_status"] == "unknown"
