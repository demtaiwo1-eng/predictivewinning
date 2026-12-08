from predictivewinning.sportybet_team_info import (
    build_team_info_record, parse_form_card, summarize_form
)


def test_parse_form_card_keeps_date_and_match_id_missing():
    row = parse_form_card("D EVE2:2Everton", order=0)
    assert row["result"] == "D"
    assert row["opponent_code"] == "EVE"
    assert row["opponent_name"] == "Everton"
    assert row["team_goals"] == 2
    assert row["opponent_goals"] == 2
    assert row["match_date"] is None
    assert row["match_id"] is None
    assert row["historical_label_eligible"] is False


def test_parse_form_card_uses_result_to_orient_score_without_claiming_venue():
    row = parse_form_card("W MUN0:4Manchester United")
    assert row["team_goals"] == 4
    assert row["opponent_goals"] == 0
    assert row["score_consistent_with_result"] is True
    assert "venue" not in row


def test_parse_form_card_rejects_incomplete_or_unrecognized_text():
    assert parse_form_card("Everton 2:2 Fulham") is None
    assert parse_form_card("D Everton") is None


def test_form_summary_is_context_only():
    rows = [parse_form_card("W MUN0:4Manchester United"), parse_form_card("D EVE2:2Everton")]
    summary = summarize_form(rows)
    assert summary["wins"] == 1
    assert summary["draws"] == 1
    assert summary["points"] == 4
    assert summary["model_input_eligible"] is False
    assert summary["dates_verified"] is False


def test_team_info_record_requires_exact_sportybet_event_id_and_teams():
    fixture = {
        "event_id": "sr:match:72221484",
        "home": "Fulham",
        "away": "Brentford",
        "league": "Premier League",
        "kickoff": "2026-12-12T10:00:00+00:00",
    }
    record = build_team_info_record(
        fixture,
        "https://www.sportybet.com/ng/sport/football/England/Premier_League/Fulham_vs_Brentford/sr:match:72221484",
        "Saturday 12/12 10:00 Fulham vs Brentford ID:12492",
        "Head to Head 1.1 Scored 1.9",
        [parse_form_card("D EVE2:2Everton")],
        [parse_form_card("W MUN0:4Manchester United")],
        captured_at="2026-12-07T22:00:00+00:00",
    )
    assert record["event_id"] == "sr:match:72221484"
    assert record["provider_match_id"] == "72221484"
    assert record["sportybet_display_id"] == "12492"
    assert record["data_quality"]["training_eligible"] is False
    assert record["data_quality"]["model_input_eligible"] is False


def test_team_info_record_rejects_event_id_or_team_mismatch():
    fixture = {"event_id": "sr:match:72221484", "home": "Fulham", "away": "Brentford"}
    args = (
        fixture,
        "https://www.sportybet.com/ng/sport/football/sr:match:99999",
        "Fulham vs Brentford ID:12492",
        "",
        [],
        [],
    )
    import pytest
    with pytest.raises(ValueError, match="provider match ID"):
        build_team_info_record(*args)


def test_fixture_priority_uses_only_active_odds_inside_research_band():
    from scripts.collect_sportybet_team_info import _fixture_priority

    strong = {
        "event_id": "a",
        "kickoff": "2026-12-10",
        "markets": [{"outcomes": [
            {"odds": 2.8, "active": True},
            {"odds": 3.6, "active": True},
            {"odds": 3.2, "active": False},
            {"odds": 4.0, "active": True},
        ]}],
    }
    weak = {
        "event_id": "b",
        "kickoff": "2026-12-09",
        "markets": [{"outcomes": [
            {"odds": 2.79, "active": True},
            {"odds": 3.61, "active": True},
        ]}],
    }
    assert _fixture_priority(strong) < _fixture_priority(weak)


def test_build_match_url_uses_country_league_teams_and_exact_sr_match_id():
    from scripts.collect_sportybet_team_info import build_match_url

    fixture = {
        "event_id": "sr:match:72221484",
        "country": "England",
        "league": "Premier League",
        "home": "Fulham",
        "away": "Brentford",
    }
    assert build_match_url(fixture) == (
        "https://www.sportybet.com/ng/sport/football/England/Premier_League/"
        "Fulham_vs_Brentford/sr:match:72221484"
    )


def test_build_match_url_handles_international_competition_slug():
    from scripts.collect_sportybet_team_info import build_match_url

    fixture = {
        "event_id": "sr:match:74166058",
        "country": "International Clubs",
        "league": "UEFA Champions League",
        "home": "Aston Villa",
        "away": "PSG",
    }
    assert build_match_url(fixture) == (
        "https://www.sportybet.com/ng/sport/football/International_Clubs/"
        "UEFA_Champions_League/Aston_Villa_vs_PSG/sr:match:74166058"
    )


def test_parse_form_card_preserves_provider_match_id_without_claiming_date_or_label():
    row = parse_form_card("D EVE2:2Everton", order=1, provider_match_id="72221464")
    assert row["match_id"] == "72221464"
    assert row["match_id_source"] == "data-sr-match-id"
    assert row["match_id_verified"] is False
    assert row["match_date"] is None
    assert row["historical_label_eligible"] is False


def test_parse_form_card_rejects_non_numeric_provider_match_id():
    row = parse_form_card("W MUN0:4Manchester United", provider_match_id="not-an-id")
    assert row["match_id"] is None
    assert row["match_id_source"] is None


def test_team_info_record_reports_visible_ids_but_keeps_form_context_only():
    fixture = {
        "event_id": "sr:match:72221484",
        "home": "Fulham",
        "away": "Brentford",
        "league": "Premier League",
        "kickoff": "2026-12-12T10:00:00+00:00",
    }
    record = build_team_info_record(
        fixture,
        "https://www.sportybet.com/ng/sport/football/England/Premier_League/Fulham_vs_Brentford/sr:match:72221484",
        "Saturday 12/12 10:00 Fulham vs Brentford ID:12492",
        "Head to Head 1.1 Scored 1.9",
        [parse_form_card("D EVE2:2Everton", provider_match_id="72221464")],
        [parse_form_card("W MUN0:4Manchester United", provider_match_id="72221460")],
        context_sections={"head_to_head": "Head to Head"},
    )
    assert record["data_quality"]["recent_form_provider_match_ids_present"] == 2
    assert record["data_quality"]["recent_form_match_ids_verified"] is False
    assert record["data_quality"]["training_eligible"] is False
    assert record["context_sections"]["head_to_head"] == "Head to Head"


def test_team_info_record_accepts_header_only_page_without_promoting_missing_panel():
    fixture = {
        "event_id": "sr:match:72221484",
        "home": "Fulham",
        "away": "Brentford",
        "league": "Premier League",
        "kickoff": "2026-12-12T10:00:00+00:00",
    }
    record = build_team_info_record(
        fixture,
        "https://www.sportybet.com/ng/sport/football/England/Premier_League/Fulham_vs_Brentford/sr:match:72221484",
        "Saturday 12/12 10:00 Fulham vs Brentford ID:12492",
        "",
        [],
        [],
        context_sections={},
    )
    assert record["event_id"] == "sr:match:72221484"
    assert record["summary_text"] == ""
    assert record["recent_form"]["home"] == []
    assert record["data_quality"]["training_eligible"] is False
    assert record["data_quality"]["model_input_eligible"] is False
