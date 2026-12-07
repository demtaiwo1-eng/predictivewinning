"""Build a transparent 2.00–5.00 deep-odds research shortlist from a live snapshot.

This is discovery only: no probabilities are inferred from prices, no selection is
model-approved, and no booking/share-code request is made by this script.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MIN_ODDS = 2.00
MAX_ODDS = 5.00


def build_candidates(snapshot: dict) -> dict:
    candidates = []
    for fixture in snapshot.get("fixtures", []):
        for market in fixture.get("markets", []):
            market_id = str(market.get("market_id", ""))
            outcomes = market.get("outcomes", [])
            for outcome in outcomes:
                try:
                    odds = float(outcome.get("odds"))
                except (TypeError, ValueError):
                    continue
                if not outcome.get("active") or not MIN_ODDS <= odds <= MAX_ODDS:
                    continue
                opposing = [
                    {
                        "outcome_id": str(other.get("outcome_id", "")),
                        "name": str(other.get("name", "")),
                        "odds": float(other["odds"]),
                        "active": bool(other.get("active")),
                    }
                    for other in outcomes
                    if str(other.get("outcome_id", "")) != str(outcome.get("outcome_id", ""))
                    and other.get("odds") is not None
                ]
                candidates.append({
                    "event_id": str(fixture.get("event_id", "")),
                    "event": f'{fixture.get("home", "")} vs {fixture.get("away", "")}',
                    "league": fixture.get("league"),
                    "country": fixture.get("country"),
                    "kickoff": fixture.get("kickoff"),
                    "market_id": market_id,
                    "market": market.get("name"),
                    "specifier": market.get("specifier"),
                    "outcome_id": str(outcome.get("outcome_id", "")),
                    "selection": outcome.get("name"),
                    "decimal_odds": odds,
                    "opposing_outcomes": opposing,
                    "model_probability": None,
                    "expected_value": None,
                    "status": "research_only_model_validation_required",
                    "booking_eligible": False,
                })
    candidates.sort(key=lambda item: (-item["decimal_odds"], item["event"], item["market"]))
    return {
        "status": "research_candidates_built",
        "source_captured_at": snapshot.get("captured_at"),
        "odds_filter": {"minimum_decimal": MIN_ODDS, "maximum_decimal": MAX_ODDS},
        "market_scope": "all supported non-result markets in the supplied live snapshot",
        "candidate_count": len(candidates),
        "model_approved_count": 0,
        "booking_requests_made": 0,
        "wager_placed": False,
        "candidates": candidates,
        "notes": [
            "Odds are discovery filters, not probabilities or evidence of value.",
            "Every candidate requires an independently validated market-specific model probability.",
            "Existing sample-size, calibration, baseline, freshness and positive-EV gates remain mandatory.",
            "The share-code validator retains its separate minimum live-odds and exact-market checks.",
            "H/D/A and result markets remain excluded by the existing feed and booking safeguards.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", default="data/sportybet-live-snapshot.json")
    parser.add_argument("--output", default="data/deep-odds-research.json")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    report = build_candidates(snapshot)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in (
        "status", "source_captured_at", "odds_filter", "market_scope",
        "candidate_count", "model_approved_count", "booking_requests_made",
        "wager_placed"
    )}, indent=2))


if __name__ == "__main__":
    main()
