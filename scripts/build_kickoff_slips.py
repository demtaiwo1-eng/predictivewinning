"""Build time-windowed shortlists from verified public fixture/market snapshots."""
from __future__ import annotations
import argparse
import itertools
import json
import os
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from predictivewinning.markets import estimate_market_probability
from predictivewinning.independent_event_model import IndependentEventModel

TZ = ZoneInfo("Africa/Lagos")
WINDOWS = (("by_1730", time(17, 30)), ("by_1800", time(18, 0)))
MIN_SELECTION_ODDS = 2.80
RESULT_MARKETS = {"1x2", "match_result", "home_draw_away", "home win", "draw", "away win", "double chance", "double_chance", "draw no bet", "draw_no_bet"}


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
        kickoff = parse_dt(fixture["kickoff"])
        if kickoff <= now.astimezone(TZ) or fixture.get("status", "upcoming").lower() not in {"upcoming", "scheduled"}:
            continue
        rates = dict(fixture.get("model_inputs", {}))
        if event_model is not None:
            competition = fixture.get("competition") or fixture.get("league")
            if competition and fixture.get("home") and fixture.get("away"):
                try:
                    rates.update(event_model.predict(competition, fixture["home"], fixture["away"]))
                except ValueError:
                    # Keep other independently modelled markets (for example goals);
                    # corner/card/half markets still fail closed without their own rates.
                    pass
        fixture_id = str(fixture.get("id") or fixture.get("event_id") or "")
        if not fixture_id:
            continue
        for market in fixture.get("markets", []):
            market_type = str(market.get("market_type", market.get("market", ""))).strip().lower()
            if market_type in RESULT_MARKETS or market_type in {"1x2", "match result"}:
                continue
            try:
                odds = float(market["odds"])
                if odds < MIN_SELECTION_ODDS:
                    continue
                if not market.get("market_type"):
                    continue
                probability = estimate_market_probability(
                    market["market_type"], str(market["selection"]),
                    float(market["line"]) if market.get("line") is not None else None,
                    rates,
                )
            except (KeyError, TypeError, ValueError):
                continue
            if not 0 < probability < 1:
                continue
            implied = 1 / odds
            edge = probability - implied
            ev = probability * odds - 1
            if ev <= 0:
                continue
            rows.append({
                "fixture_id": fixture_id,
                "event_id": str(fixture.get("event_id") or fixture.get("id") or ""),
                "market_id": market.get("market_id"), "specifier": market.get("specifier"),
                "outcome_id": market.get("outcome_id"),
                "match": f'{fixture["home"]} vs {fixture["away"]}',
                "kickoff": kickoff.isoformat(),
                "market": str(market.get("market_type") or market.get("market")),
                "selection": str(market["selection"]),
                "line": market.get("line"),
                "odds": round(odds, 3),
                "model_probability": round(probability, 4),
                "implied_probability": round(implied, 4),
                "estimated_ev": round(ev, 4),
                "edge": round(edge, 4),
                "source": market.get("source") or snapshot.get("source_url"),
            })
    return rows


def make_pair_tickets(rows: list[dict], limit: int = 2) -> list[dict]:
    pairs = []
    for left, right in itertools.combinations(rows, 2):
        if left["fixture_id"] == right["fixture_id"]:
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
        "source_url": snapshot.get("source_url"),
        "snapshot_captured_at": snapshot.get("captured_at"),
        "windows": {},
        "limitations": [
            "No H/D/A markets are considered; every proposed leg must be a supported alternative market.",
            "Every individual selection must have odds of at least 2.80 and positive model expected value.",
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
