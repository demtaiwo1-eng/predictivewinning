"""Build time-windowed shortlists from verified public fixture/market snapshots."""
from __future__ import annotations
import argparse
import itertools
import json
import os
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from predictivewinning.markets import estimate_market_probability
from predictivewinning.independent_event_model import IndependentEventModel

TZ = ZoneInfo("Africa/Lagos")
WINDOWS = (("by_1730", time(17, 30)), ("by_1800", time(18, 0)))
MIN_SELECTION_ODDS = 2.00
MAX_SELECTION_ODDS = 4.00
RESULT_MARKETS = {"1x2", "match_result", "home_draw_away", "home win", "draw", "away win", "double chance", "double_chance", "draw no bet", "draw_no_bet"}


def _is_upcoming(status: object) -> bool:
    return str(status or "").strip().casefold() in {
        "upcoming", "scheduled", "not start", "not_started", "not started", "0"
    }


def _sportybet_first_half_market(market: dict) -> dict | None:
    """Normalize only an unambiguous SportyBet first-half total-goals market."""
    import re
    name = str(market.get("name") or market.get("desc") or "").casefold()
    first_half = any(token in name for token in ("first half", "1st half", "1st-half", "1h "))
    if not first_half or any(token in name for token in ("corner", "card", "booking")):
        return None
    if not any(token in name for token in ("goal", "over/under", "over under", "total")):
        return None
    if str(market.get("status", "")).strip().casefold() not in {"0", "active"}:
        return None
    specifier = str(market.get("specifier") or "")
    match = re.search(r"(?:total|goals?)\s*=\s*(\d+(?:\.\d+)?)", specifier, re.I)
    if not match:
        match = re.search(r"\b(0\.5|1\.5)\b", name)
    if not match or float(match.group(1)) not in {0.5, 1.5}:
        return None
    line = float(match.group(1))
    outcomes = []
    for outcome in market.get("outcomes", []):
        label = str(outcome.get("name") or outcome.get("desc") or "").strip()
        found = re.match(r"^(over|under)(?:\s+\d+(?:\.\d+)?)?\b", label, re.I)
        if not found or outcome.get("active") is not True:
            continue
        outcomes.append({
            "market_type": "first_half_total_goals",
            "selection": found.group(1).title(),
            "line": line,
            "odds": outcome.get("odds"),
            "market_id": str(market.get("market_id") or market.get("id") or ""),
            "specifier": market.get("specifier"),
            "outcome_id": str(outcome.get("outcome_id") or outcome.get("id") or ""),
            "source": "SportyBet",
        })
    return {"outcomes": outcomes} if outcomes else None


def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"kickoff must include timezone offset: {value}")
    return dt.astimezone(TZ)


def candidate_rows(snapshot: dict, now: datetime) -> list[dict]:
    captured = datetime.fromisoformat(snapshot["captured_at"].replace("Z", "+00:00"))
    if captured.tzinfo is None:
        raise ValueError("captured_at must include timezone offset")
    age = (now.astimezone(TZ) - captured.astimezone(TZ)).total_seconds()
    if age < -60 or age > 15 * 60:
        raise ValueError("fixture/odds snapshot is not fresh (maximum age: 15 minutes)")
    rows = []
    event_model = None
    artifact_path = Path(os.getenv("INDEPENDENT_EVENT_MODEL_PATH", "data/independent-event-model.json"))
    if artifact_path.is_file():
        event_model = IndependentEventModel.from_dict(json.loads(artifact_path.read_text(encoding="utf-8")))
    for fixture in snapshot.get("fixtures", []):
        kickoff_value = fixture.get("kickoff")
        if not kickoff_value or not _is_upcoming(fixture.get("status")):
            continue
        kickoff = parse_dt(kickoff_value)
        if kickoff <= now.astimezone(TZ):
            continue
        rates = dict(fixture.get("model_inputs", {}))
        competition = fixture.get("competition") or fixture.get("league")
        country = fixture.get("country")
        if event_model is not None and competition and fixture.get("home") and fixture.get("away"):
            try:
                rates.update(event_model.predict(competition, fixture["home"], fixture["away"], country=country))
            except ValueError:
                pass
        fixture_id = str(fixture.get("id") or fixture.get("event_id") or "")
        if not fixture_id:
            continue
        for raw_market in fixture.get("markets", []):
            if raw_market.get("market_type"):
                market_options = [raw_market]
            else:
                normalized = _sportybet_first_half_market(raw_market)
                market_options = normalized["outcomes"] if normalized else []
            for market in market_options:
                provider = str(market.get("source_provider") or "").strip().lower()
                if provider in {"api-football", "manual-user-supplied"}:
                    updated = market.get("odds_last_update")
                    try:
                        update_dt = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
                        age_seconds = (now.astimezone(timezone.utc) - update_dt.astimezone(timezone.utc)).total_seconds()
                        if update_dt.tzinfo is None or age_seconds < -60 or age_seconds > 4 * 60 * 60:
                            continue
                    except (TypeError, ValueError):
                        continue
                market_type = str(market.get("market_type", market.get("market", ""))).strip().lower()
                if market_type in RESULT_MARKETS or not market_type:
                    continue

                # A proposal must be selectable on SportyBet, not merely modelable.
                # Names and internal fixture IDs are insufficient: require the provider's
                # exact event, market, line/specifier and outcome identifiers.
                source_name = str(market.get("source") or "").strip().casefold()
                provider = str(market.get("source_provider") or "").strip().casefold()
                if not provider and source_name == "sportybet":
                    provider = "sportybet"
                if provider != "sportybet" or market.get("booking_compatible") is False:
                    continue
                event_id = str(fixture.get("event_id") or "").strip()
                market_id = str(market.get("market_id") or "").strip()
                specifier = str(market.get("specifier") or "").strip()
                outcome_id = str(market.get("outcome_id") or "").strip()
                if not all((event_id, market_id, specifier, outcome_id)):
                    continue
                try:
                    odds = float(market["odds"])
                    if not MIN_SELECTION_ODDS <= odds <= MAX_SELECTION_ODDS:
                        continue
                    if not market_type:
                        continue
                    probability = estimate_market_probability(
                        market_type, str(market["selection"]),
                        float(market["line"]) if market.get("line") is not None else None, rates
                    )
                except (KeyError, TypeError, ValueError):
                    continue
                if not 0 < probability < 1:
                    continue
                model_validation = None
                model_market_key = None
                if market_type == "first_half_total_goals":
                    model_market_key = f"first_half_goals_over_{str(float(market['line'])).replace('.', '_')}"
                    gate = (rates.get("market_gates") or {}).get(model_market_key)
                    if not isinstance(gate, dict) or gate.get("passed") is not True:
                        continue
                    model_validation = {
                        "passed": True, "market_key": model_market_key,
                        "test_matches": gate.get("test_matches"),
                        "calibration_matches": gate.get("calibration_matches"),
                        "brier": gate.get("brier"), "baseline_brier": gate.get("baseline_brier"),
                        "log_loss": gate.get("log_loss"), "baseline_log_loss": gate.get("baseline_log_loss"),
                        "ece": gate.get("ece"), "data_age_days": gate.get("data_age_days"),
                    }
                implied = 1 / odds
                edge = probability - implied
                ev = probability * odds - 1
                if ev <= 0:
                    continue
                rows.append({
                    "fixture_id": fixture_id,
                    "event_id": event_id,
                    "market_id": market_id, "specifier": specifier,
                    "outcome_id": outcome_id,
                    "match": f'{fixture["home"]} vs {fixture["away"]}',
                    "kickoff": kickoff.isoformat(),
                    "market": market_type, "selection": str(market["selection"]),
                    "line": market.get("line"), "odds": round(odds, 3),
                    "model_probability": round(probability, 4),
                    "implied_probability": round(implied, 4),
                    "estimated_ev": round(ev, 4), "edge": round(edge, 4),
                    "model_market_key": model_market_key, "model_validation": model_validation,
                    "source": market.get("source") or market.get("source_provider") or snapshot.get("source_url"),
                    "source_provider": provider or ("sportybet" if market.get("source") == "SportyBet" else "unknown"),
                    "source_bookmaker": market.get("source_bookmaker"),
                    "source_bookmaker_id": market.get("source_bookmaker_id"),
                    "odds_last_update": market.get("odds_last_update"),
                    "booking_compatible": True,
                })
    return rows


def make_pair_tickets(rows: list[dict], limit: int = 2) -> list[dict]:
    pairs = []
    for left, right in itertools.combinations(rows, 2):
        if left["fixture_id"] == right["fixture_id"]:
            continue
        if any(not str(leg.get(key) or "").strip()
               for leg in (left, right)
               for key in ("event_id", "market_id", "specifier", "outcome_id")):
            continue
        if any(leg.get("source_provider") != "sportybet" or leg.get("booking_compatible") is not True
               for leg in (left, right)):
            continue
        if any(not MIN_SELECTION_ODDS <= float(leg.get("odds", 0)) <= MAX_SELECTION_ODDS
               for leg in (left, right)):
            continue
        combined = left["odds"] * right["odds"]
        score = left["edge"] + right["edge"] + 0.25 * (left["estimated_ev"] + right["estimated_ev"])
        pairs.append((score, left, right, combined))
    pairs.sort(key=lambda x: x[0], reverse=True)
    chosen, used = [], set()
    for score, left, right, combined in pairs:
        signature = frozenset((left["fixture_id"], right["fixture_id"]))
        if signature in used:
            continue
        used.add(signature)
        chosen.append({
            "proposal": len(chosen) + 1,
            "legs": [left, right],
            "combined_decimal_odds": round(combined, 3),
            "ranking_score": round(score, 4),
            "sportybet_booking_code": None,
            "booking_code_status": "Not generated; SportyBet must generate a real share/booking code from the actual selections.",
        })
        if len(chosen) >= limit:
            break
    return chosen


def build_report(snapshot: dict, now: datetime) -> dict:
    rows = candidate_rows(snapshot, now)
    output = {
        "generated_at": now.astimezone(TZ).isoformat(),
        "timezone": "Africa/Lagos",
        "minimum_selection_odds": MIN_SELECTION_ODDS,
        "maximum_selection_odds": MAX_SELECTION_ODDS,
        "source_url": snapshot.get("source_url"),
        "snapshot_captured_at": snapshot.get("captured_at"),
        "windows": {},
        "limitations": [
            "No H/D/A markets are considered; every proposed leg must be a supported alternative market.",
            "Every individual selection must have odds of between 2.00 and 4.00 inclusive, with positive model expected value.",
            "Goal, corner, card and half markets require the corresponding independent model rates.",
            "Model rates require historical data, opponent adjustment, calibration and out-of-sample backtesting.",
            "Proposals are not booking codes or bets; verify current SportyBet price and event status before use.",
            "Accumulator legs can be correlated; multiplied odds do not establish the probability of winning.",
        ],
    }
    for key, cutoff in WINDOWS:
        eligible = [
            row for row in rows
            if parse_dt(row["kickoff"]).date() == now.astimezone(TZ).date()
            and parse_dt(row["kickoff"]).timetz().replace(tzinfo=None) <= cutoff
        ]
        eligible.sort(key=lambda r: (r["estimated_ev"], r["edge"]), reverse=True)
        proposals = make_pair_tickets(eligible, limit=2)
        output["windows"][key] = {
            "cutoff_local": cutoff.strftime("%H:%M"),
            "eligible_selections": len(eligible),
            "proposals": proposals,
            "status": "ready_for_manual_review" if proposals else "insufficient_verified_pre_match_data",
        }
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/fixtures_snapshot.json")
    parser.add_argument("--output", default="data/kickoff_shortlist.json")
    parser.add_argument("--now", help="ISO datetime with timezone; defaults to current Africa/Lagos time")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.input).read_text(encoding="utf-8"))
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(TZ)
    if now.tzinfo is None:
        raise SystemExit("--now must include a timezone offset")
    report = build_report(snapshot, now)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
