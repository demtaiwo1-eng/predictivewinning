"""Safe parsing and quality gates for SportyBet's public team-information panel.

Recent-form cards expose provider match IDs in the rendered DOM, but not match
dates. IDs are retained as provenance for later reconciliation; they are not
independently verified historical labels or calibrated model inputs.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone


def normalize_name(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split())


def parse_form_card(value: str, order: int = 0, provider_match_id: str | None = None) -> dict | None:
    """Parse a W/D/L + opponent + score card and preserve its visible provider ID."""
    text = " ".join(str(value or "").split())
    result_match = re.match(r"^([WDL])(?:\s+|$)", text, re.IGNORECASE)
    score_match = re.search(r"(\d{1,2})\s*:\s*(\d{1,2})", text)
    if not result_match or not score_match:
        return None

    raw_id = str(provider_match_id or "").strip()
    provider_id = raw_id if re.fullmatch(r"\d+", raw_id) else None
    result = result_match.group(1).upper()
    prefix = text[result_match.end():score_match.start()].strip()
    suffix = text[score_match.end():].strip()
    tokens = prefix.split()
    opponent_code = tokens[0] if tokens else None
    opponent_name = suffix or (tokens[1] if len(tokens) > 1 else opponent_code)
    home_goals, away_goals = (int(part) for part in score_match.groups())

    if result == "W":
        team_goals, opponent_goals = max(home_goals, away_goals), min(home_goals, away_goals)
        consistent = home_goals != away_goals
    elif result == "L":
        team_goals, opponent_goals = min(home_goals, away_goals), max(home_goals, away_goals)
        consistent = home_goals != away_goals
    else:
        team_goals, opponent_goals = home_goals, away_goals
        consistent = home_goals == away_goals

    return {
        "form_order": int(order),
        "result": result,
        "opponent_code": opponent_code,
        "opponent_name": opponent_name,
        "displayed_score": f"{home_goals}:{away_goals}",
        "team_goals": team_goals,
        "opponent_goals": opponent_goals,
        "score_consistent_with_result": consistent,
        "match_date": None,
        "match_id": provider_id,
        "match_id_source": "data-sr-match-id" if provider_id else None,
        "match_id_verified": False,
        "historical_label_eligible": False,
    }


def summarize_form(cards: list[dict]) -> dict:
    valid = [card for card in cards if isinstance(card, dict)]
    wins = sum(card.get("result") == "W" for card in valid)
    draws = sum(card.get("result") == "D" for card in valid)
    losses = sum(card.get("result") == "L" for card in valid)
    return {
        "matches_shown": len(valid),
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "points": 3 * wins + draws,
        "goals_for": sum(int(card.get("team_goals", 0)) for card in valid),
        "goals_against": sum(int(card.get("opponent_goals", 0)) for card in valid),
        "dates_verified": False,
        "provider_match_ids_present": sum(bool(card.get("match_id")) for card in valid),
        "match_ids_verified": False,
        "model_input_eligible": False,
    }


def build_team_info_record(
    fixture: dict,
    source_url: str,
    page_header: str,
    panel_text: str,
    home_form: list[dict],
    away_form: list[dict],
    captured_at: str | None = None,
    context_sections: dict | None = None,
) -> dict:
    """Bind the page snapshot to one exact SportyBet event or fail closed."""
    event_id = str(fixture.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("Fixture has no SportyBet event ID")

    provider_match = re.search(r"sr:match:(\d+)", str(source_url))
    feed_match = re.fullmatch(r"sr:match:(\d+)", event_id)
    if not provider_match or not feed_match or provider_match.group(1) != feed_match.group(1):
        raise ValueError("Team-information URL provider match ID does not match the live fixture")
    display_id_match = re.search(r"\bID\s*:\s*(\d+)\b", str(page_header), re.IGNORECASE)

    header = normalize_name(page_header)
    for side in ("home", "away"):
        team = normalize_name(fixture.get(side))
        if not team or team not in header:
            raise ValueError(f"Team-information page does not confirm fixture {side} team")

    stamp = captured_at or datetime.now(timezone.utc).isoformat()
    home = [item for item in home_form if item]
    away = [item for item in away_form if item]
    provider_ids_present = sum(bool(item.get("match_id")) for item in home + away)

    return {
        "event_id": event_id,
        "home": str(fixture.get("home") or ""),
        "away": str(fixture.get("away") or ""),
        "league": fixture.get("league"),
        "country": fixture.get("country"),
        "kickoff": fixture.get("kickoff"),
        "captured_at": stamp,
        "source_url": source_url,
        "source_type": "public_sportybet_match_details_ui",
        "source_provider": "SportyBet page with Sportradar-branded match-information widget; underlying API provenance not independently verified",
        "provider_match_id": provider_match.group(1),
        "sportybet_display_id": display_id_match.group(1) if display_id_match else None,
        "recent_form": {"home": home, "away": away},
        "recent_form_summary": {
            "home": summarize_form(home),
            "away": summarize_form(away),
        },
        "context_sections": context_sections or {},
        "summary_text": " ".join(str(panel_text or "").split()),
        "data_quality": {
            "event_id_exact_match": True,
            "team_names_confirmed": True,
            "recent_form_dates_available": False,
            "recent_form_provider_match_ids_present": provider_ids_present,
            "recent_form_match_ids_verified": False,
            "historical_labels_verified": False,
            "training_eligible": False,
            "model_input_eligible": False,
            "usage": "context_only",
        },
    }
