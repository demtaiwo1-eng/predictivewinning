from datetime import datetime, timedelta, timezone

from predictivewinning.historical_model import HistoricalTeamModel
from predictivewinning.jackpot_pipeline import scan_jackpot_1x2


def sample_inputs(count=12, provider_age_minutes=5):
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    model = HistoricalTeamModel()
    for index in range(12):
        model.update({
            "date": now - timedelta(days=30-index),
            "home_team": "Home FC", "away_team": "Away FC",
            "home_goals": 2, "away_goals": 0,
        })
    validation = {
        "eligible": True, "calibrated_holdout": {"log_loss": 0.4, "brier_score": 0.3},
    }
    artifact = {"models": {
        "ENG_1_premier-league": {
            "model": model.to_dict(), "temperature": 1.0,
            "latest_label_date": "2026-12-11",
            "validation": validation,
            "model_version": "competition-1x2-poisson-elo-v1",
        }
    }}
    fixtures, provider_events = [], []
    for index in range(count):
        kickoff = (now + timedelta(days=1, hours=index)).isoformat()
        event_id = f"espn-event-{index}"
        provider_id = f"sporty-event-{index}"
        fixtures.append({
            "event_id": event_id, "home": "Home FC", "away": "Away FC",
            "league": "ENG_1_premier-league", "country": "England",
            "kickoff": kickoff, "status": "STATUS_SCHEDULED",
        })
        provider_events.append({
            "event_id": provider_id, "home": "Home FC", "away": "Away FC",
            "league": "Premier League", "country": "England",
            "kickoff": kickoff, "status": "not start",
            "markets": [{
                "market_id": "1", "name": "1X2", "active": True, "specifier": None,
                "outcomes": [
                    {"outcome_id": "1", "name": "1", "odds": 2.2, "active": True},
                    {"outcome_id": "2", "name": "X", "odds": 3.4, "active": True},
                    {"outcome_id": "3", "name": "2", "odds": 3.6, "active": True},
                ],
            }],
        })
    fixture_feed = {
        "source": "ESPN public soccer scoreboard",
        "captured_at": (now - timedelta(minutes=5)).isoformat(),
        "fixtures": fixtures,
    }
    sportybet_snapshot = {
        "source": "SportyBet Nigeria public web feed (undocumented; unsupported)",
        "captured_at": (now - timedelta(minutes=provider_age_minutes)).isoformat(),
        "fixtures": provider_events,
    }
    aliases = {"England|Premier League": "ENG_1_premier-league"}
    return fixture_feed, artifact, sportybet_snapshot, aliases, now


def test_pipeline_builds_exactly_twelve_approved_modal_1x2_selections():
    fixtures, model, sportybet, aliases, now = sample_inputs(12)
    result = scan_jackpot_1x2(
        fixture_feed=fixtures, model_artifact=model, sportybet_snapshot=sportybet,
        sportybet_competition_aliases=aliases, now=now,
    )
    assert result["approved_count"] == 12
    assert result["jackpot_12_ready"] is True
    assert len(result["jackpot_12_line"]) == 12
    assert all(x["outcome"] == "home" for x in result["jackpot_12_line"])
    assert all(x["expected_value_per_unit_stake"] > 0 for x in result["jackpot_12_line"])
    assert result["wager_placed"] is False
    assert result["booking_code_created"] is False


def test_pipeline_never_pads_a_jackpot_line_with_fewer_than_twelve_approved():
    fixtures, model, sportybet, aliases, now = sample_inputs(11)
    result = scan_jackpot_1x2(
        fixture_feed=fixtures, model_artifact=model, sportybet_snapshot=sportybet,
        sportybet_competition_aliases=aliases, now=now,
    )
    assert result["approved_count"] == 11
    assert result["jackpot_12_ready"] is False
    assert result["jackpot_12_line"] == []


def test_pipeline_blocks_stale_provider_prices_before_any_selection():
    fixtures, model, sportybet, aliases, now = sample_inputs(12, provider_age_minutes=16)
    result = scan_jackpot_1x2(
        fixture_feed=fixtures, model_artifact=model, sportybet_snapshot=sportybet,
        sportybet_competition_aliases=aliases, now=now,
    )
    assert result["status"] == "blocked"
    assert result["approved_count"] == 0
    assert result["jackpot_12_line"] == []
    assert any("0–15 minutes" in reason for reason in result["blockers"])


def test_pipeline_requires_exact_reviewed_competition_alias():
    fixtures, model, sportybet, aliases, now = sample_inputs(1)
    result = scan_jackpot_1x2(
        fixture_feed=fixtures, model_artifact=model, sportybet_snapshot=sportybet,
        sportybet_competition_aliases={}, now=now,
    )
    assert result["approved_count"] == 0
    assert result["blocked_candidates"]
    assert result["blocked_candidates"][0]["provider_matches"] == 0

def test_pipeline_does_not_trust_model_presence_without_eligible_validation_record():
    fixtures, model, sportybet, aliases, now = sample_inputs(1)
    model["models"]["ENG_1_premier-league"]["validation"]["eligible"] = False
    result = scan_jackpot_1x2(
        fixture_feed=fixtures, model_artifact=model, sportybet_snapshot=sportybet,
        sportybet_competition_aliases=aliases, now=now,
    )
    assert result["approved_count"] == 0
    assert any("passing calibration/holdout validation record" in item["reason"] for item in result["blocked_candidates"])

def test_pipeline_applies_exact_team_aliases_before_independent_prediction():
    fixtures, model, sportybet, aliases, now = sample_inputs(1)
    fixtures["fixtures"][0]["home"] = "ESPN Home"
    fixtures["fixtures"][0]["away"] = "ESPN Away"
    sportybet["fixtures"][0]["home"] = "ESPN Home"
    sportybet["fixtures"][0]["away"] = "ESPN Away"
    team_aliases = {"ENG_1_premier-league": {
        "ESPN Home": "Home FC", "ESPN Away": "Away FC",
    }}
    result = scan_jackpot_1x2(
        fixture_feed=fixtures, model_artifact=model, sportybet_snapshot=sportybet,
        sportybet_competition_aliases=aliases, team_aliases=team_aliases, now=now,
    )
    assert result["approved_count"] == 1
    assert result["approved_selections"][0]["home_team_model_key"] == "Home FC"
    assert result["approved_selections"][0]["away_team_model_key"] == "Away FC"
