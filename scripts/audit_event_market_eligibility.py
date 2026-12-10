"""Audit independent per-competition event-market deployment gates.

A passing historical gate is necessary but not sufficient for a live selection:
current bookmaker odds, exact market IDs, an independently estimated probability,
and positive expected value are still required.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.independent_event_model import load_model_artifact

MIN_SELECTION_ODDS = 2.80
MAX_SELECTION_ODDS = 3.60

MARKETS = (
    "corners_over_7_5", "corners_over_8_5", "corners_over_9_5", "corners_over_10_5",
    "cards_over_2_5", "cards_over_3_5", "cards_over_4_5", "cards_over_5_5",
    "first_half_goals_over_0_5", "first_half_goals_over_1_5",
)

def build_report(model: dict) -> dict:
    gates = model.get("market_gates") or {}
    competitions = []
    counts = {key: {"evaluated": 0, "passed": 0} for key in MARKETS}
    for competition, values in sorted(gates.items()):
        if competition == "*" or not isinstance(values, dict):
            continue
        rows = []
        for market in MARKETS:
            gate = values.get(market)
            if not isinstance(gate, dict):
                continue
            counts[market]["evaluated"] += 1
            if gate.get("passed") is True:
                counts[market]["passed"] += 1
            rows.append({
                "market": market,
                "passed": gate.get("passed") is True,
                "test_matches": gate.get("test_matches"),
                "calibration_matches": gate.get("calibration_matches"),
                "brier": gate.get("brier"),
                "baseline_brier": gate.get("baseline_brier"),
                "log_loss": gate.get("log_loss"),
                "baseline_log_loss": gate.get("baseline_log_loss"),
                "ece": gate.get("ece"),
                "data_age_days": gate.get("data_age_days"),
                "latest_label_date": gate.get("latest_label_date"),
                "reasons": gate.get("reasons") or [],
            })
        first5 = values.get("first5_goal")
        if rows or first5 is not None:
            competitions.append({
                "competition": competition,
                "passed_markets": [row["market"] for row in rows if row["passed"]],
                "first5_goal_gate_passed": first5 is True,
                "market_gates": rows,
            })
    passed_competitions = sorted({
        row["competition"] for row in competitions
        if row["passed_markets"]
    })
    return {
        "model_version": model.get("version"),
        "competition_count_in_model": len(model.get("competitions") or {}),
        "competition_gate_count": len(competitions),
        "market_gate_counts": counts,
        "competitions_with_at_least_one_passing_market": passed_competitions,
        "competitions": competitions,
        "selection_status": "research_gate_pass_only_live_odds_required",
        "selection_requirements": [
            "A passing market-specific out-of-sample gate",
            f"Current, timestamped bookmaker odds between {MIN_SELECTION_ODDS:.2f} and {MAX_SELECTION_ODDS:.2f} inclusive",
            "Exact event, market, specifier and outcome identifiers verified against the live bookmaker feed",
            "Independent probability with positive expected value at the current price",
        ],
        "booking_code": None,
        "wager_placed": False,
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/independent-event-model.json")
    parser.add_argument("--output", default="data/event-market-eligibility-audit.json")
    args = parser.parse_args()
    model = load_model_artifact(args.input)
    report = build_report(model)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "competition_count_in_model": report["competition_count_in_model"],
        "competition_gate_count": report["competition_gate_count"],
        "market_gate_counts": report["market_gate_counts"],
        "competitions_with_at_least_one_passing_market": report["competitions_with_at_least_one_passing_market"],
        "selection_status": report["selection_status"],
        "output": args.output,
    }, indent=2))

if __name__ == "__main__":
    main()
