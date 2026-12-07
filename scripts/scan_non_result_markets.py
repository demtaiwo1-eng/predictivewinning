"""Scan live SportyBet corners/cards/first-half markets against validated event-model gates.

This script never books. It writes only model-qualified selections to the approved
selection file; unvalidated estimates are retained separately for research.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.independent_event_model import IndependentEventModel
from predictivewinning.sportybet import SportyBetClient, SportyBetError

MIN_ODDS = 2.80
MAX_ODDS = 3.60


def market_feature(name: str):
    value = name.casefold()
    if "corner" in value:
        return "corners"
    if "card" in value:
        return "cards"
    if "1st half" in value or "first half" in value:
        return "first_half_goals"
    return None


def market_line(specifier):
    match = re.search(r"(?:^|[;,])\s*total=([0-9]+(?:\.[0-9]+)?)", str(specifier or ""))
    return float(match.group(1)) if match else None


def scan(snapshot, model):
    approved, research, blocked = [], [], []
    for fixture in snapshot.get("fixtures", []):
        if not fixture.get("event_id") or not fixture.get("kickoff_ms"):
            continue
        for market in fixture.get("markets", []):
            feature = market_feature(market.get("name", ""))
            if not feature:
                continue
            line = market_line(market.get("specifier"))
            if line is None:
                continue
            line_key = str(line).replace(".", "_")
            model_key = f"{feature}_over_{line_key}"
            try:
                prediction = model.predict(
                    fixture.get("league", ""),
                    fixture.get("home", ""),
                    fixture.get("away", ""),
                    country=fixture.get("country"),
                )
            except (ValueError, KeyError):
                continue
            gate = prediction.get("market_gates", {}).get(model_key)
            for outcome in market.get("outcomes", []):
                if not outcome.get("active"):
                    continue
                label = str(outcome.get("name", ""))
                is_over = label.casefold().startswith("over")
                is_under = label.casefold().startswith("under")
                if not (is_over or is_under):
                    continue
                base_probability = prediction.get(model_key)
                if base_probability is None:
                    continue
                probability = float(base_probability if is_over else 1.0 - base_probability)
                odds = float(outcome.get("odds", 0))
                row = {
                    "event_id": fixture["event_id"],
                    "home_team": fixture.get("home"),
                    "away_team": fixture.get("away"),
                    "competition": fixture.get("league"),
                    "kickoff": fixture.get("kickoff"),
                    "market_id": market.get("market_id"),
                    "market_name": market.get("name"),
                    "specifier": market.get("specifier"),
                    "outcome_id": outcome.get("outcome_id"),
                    "selection": label,
                    "odds": odds,
                    "model_probability": round(probability, 6),
                    "model_market_key": model_key,
                    "model_validation": gate if isinstance(gate, dict) else None,
                    "expected_value": round(probability * odds - 1, 6),
                }
                if not isinstance(gate, dict) or gate.get("passed") is not True:
                    row["blocked_reason"] = "Market-specific out-of-sample validation gate has not passed."
                    research.append(row)
                    continue
                if odds < MIN_ODDS or odds > MAX_ODDS:
                    row["blocked_reason"] = (
                        f"Live odds must be between {MIN_ODDS:.2f} and {MAX_ODDS:.2f}."
                    )
                    blocked.append(row)
                    continue
                if probability * odds <= 1:
                    row["blocked_reason"] = "No positive expected value at the current live price."
                    blocked.append(row)
                    continue
                approved.append({
                    **row,
                    "market_id": str(row["market_id"]),
                    "outcome_id": str(row["outcome_id"]),
                    "model_market_key": model_key,
                    "model_validation": gate,
                    "validation_status": "validation_passed",
                })
    return {
        "source": snapshot.get("source"),
        "captured_at": snapshot.get("captured_at"),
        "fixture_count": snapshot.get("fixture_count"),
        "source_error": snapshot.get("feed_error"),
        "minimum_odds": MIN_ODDS,
        "approved_selection_count": len(approved),
        "approved_selections": approved,
        "research_only_count": len(research),
        "research_only": research,
        "blocked_value_or_price_count": len(blocked),
        "blocked_value_or_price": blocked,
        "booking_code": None,
        "booking_status": "Not requested by scanner. Only request a code after approved selections exist.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="data/independent-event-model.json")
    parser.add_argument("--output", default="data/non-result-market-scan.json")
    parser.add_argument("--approved-output", default="data/model-approved-selections.json")
    parser.add_argument("--snapshot", help="Use an existing captured fixture snapshot instead of making a second live request.")
    parser.add_argument("--hours", type=int, default=168)
    parser.add_argument("--pages", type=int, default=100)
    args = parser.parse_args()
    model_path = Path(args.model)
    if not model_path.is_file():
        raise SystemExit(f"Model artifact not found: {model_path}")
    model = IndependentEventModel.from_dict(json.loads(model_path.read_text(encoding="utf-8")))
    if args.snapshot:
        snapshot_path = Path(args.snapshot)
        if not snapshot_path.is_file():
            raise SystemExit(f"Fixture snapshot not found: {snapshot_path}")
        try:
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Fixture snapshot is unreadable: {exc}")
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("fixtures"), list):
            raise SystemExit("Fixture snapshot must contain a fixtures array.")
    else:
        try:
            snapshot = SportyBetClient().get_fixtures(args.hours, args.pages)
        except SportyBetError as exc:
            raise SystemExit(f"SportyBet feed unavailable ({exc.code}): {exc}")
    report = scan(snapshot, model)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    approved_path = Path(args.approved_output)
    approved_path.parent.mkdir(parents=True, exist_ok=True)
    approved_path.write_text(json.dumps({"selections": report["approved_selections"]}, indent=2), encoding="utf-8")
    print(json.dumps({
        "report": str(output),
        "approved_selection_count": report["approved_selection_count"],
        "research_only_count": report["research_only_count"],
        "blocked_value_or_price_count": report["blocked_value_or_price_count"],
        "approved_file": str(approved_path),
        "booking_code_created": False,
    }, indent=2))


if __name__ == "__main__":
    main()
