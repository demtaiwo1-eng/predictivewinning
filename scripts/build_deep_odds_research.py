"""Build deep-odds research with bookmaker consensus and opposing-outcome analysis.

Bookmaker-implied probabilities are explicitly separated from independent model
estimates. This report is discovery only and can never approve or book a selection.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MIN_ODDS = 2.80
MAX_ODDS = 5.00


def _valid_odds(value):
    try:
        odds = float(value)
    except (TypeError, ValueError):
        return None
    return odds if odds > 1.0 else None


def _model_index(model_scan):
    index = {}
    for row in (model_scan or {}).get("research_only", []) + (model_scan or {}).get("approved_selections", []):
        key = (
            str(row.get("event_id", "")),
            str(row.get("market_id", "")),
            str(row.get("specifier") or ""),
            str(row.get("outcome_id", "")),
        )
        index[key] = row
    return index


def build_candidates(snapshot: dict, model_scan: dict | None = None) -> dict:
    candidates = []
    model_index = _model_index(model_scan or {})
    model_available = model_unvalidated = market_only = 0
    for fixture in snapshot.get("fixtures", []):
        for market in fixture.get("markets", []):
            market_id = str(market.get("market_id", ""))
            specifier = market.get("specifier")
            outcomes = market.get("outcomes", [])
            active_prices = []
            complete_active_prices = True
            for item in outcomes:
                if not item.get("active"):
                    continue
                price = _valid_odds(item.get("odds"))
                if price is None:
                    complete_active_prices = False
                else:
                    active_prices.append((item, price))
            implied_sum = sum(1.0 / price for _, price in active_prices)
            can_normalize = len(active_prices) >= 2 and complete_active_prices and implied_sum > 0
            normalized = {
                str(item.get("outcome_id", "")): (1.0 / price) / implied_sum
                for item, price in active_prices
            } if can_normalize else {}

            for outcome, odds in active_prices:
                if not MIN_ODDS <= odds <= MAX_ODDS:
                    continue
                outcome_id = str(outcome.get("outcome_id", ""))
                raw_implied = 1.0 / odds
                model_key = (
                    str(fixture.get("event_id", "")), market_id,
                    str(specifier or ""), outcome_id,
                )
                model_row = model_index.get(model_key)
                model_probability = (
                    float(model_row["model_probability"])
                    if model_row and model_row.get("model_probability") is not None
                    else None
                )
                validation = model_row.get("model_validation") if model_row else None
                validation_passed = bool(isinstance(validation, dict) and validation.get("passed") is True)
                model_ev = (model_probability * odds - 1.0) if model_probability is not None else None
                if model_probability is not None:
                    model_available += 1
                    if not validation_passed:
                        model_unvalidated += 1
                    model_status = "validated_model_estimate" if validation_passed else "unvalidated_model_estimate"
                else:
                    market_only += 1
                    model_status = "no_independent_model_for_exact_market"

                opposing = []
                for other, other_odds in active_prices:
                    other_id = str(other.get("outcome_id", ""))
                    if other_id == outcome_id:
                        continue
                    other_key = (str(fixture.get("event_id", "")), market_id, str(specifier or ""), other_id)
                    other_model = model_index.get(other_key)
                    other_probability = (
                        float(other_model["model_probability"])
                        if other_model and other_model.get("model_probability") is not None
                        else None
                    )
                    opposing.append({
                        "outcome_id": other_id,
                        "name": str(other.get("name", "")),
                        "odds": other_odds,
                        "active": True,
                        "raw_implied_probability": round(1.0 / other_odds, 6),
                        "market_normalized_probability": round(normalized[other_id], 6) if other_id in normalized else None,
                        "independent_model_probability": round(other_probability, 6) if other_probability is not None else None,
                        "model_validation_passed": bool(
                            isinstance(other_model.get("model_validation"), dict)
                            and other_model["model_validation"].get("passed") is True
                        ) if other_model else False,
                    })
                candidates.append({
                    "event_id": str(fixture.get("event_id", "")),
                    "event": f'{fixture.get("home", "")} vs {fixture.get("away", "")}',
                    "league": fixture.get("league"),
                    "country": fixture.get("country"),
                    "kickoff": fixture.get("kickoff"),
                    "fixture_status": fixture.get("status"),
                    "market_id": market_id,
                    "market": market.get("name"),
                    "specifier": specifier,
                    "outcome_id": outcome_id,
                    "selection": outcome.get("name"),
                    "decimal_odds": odds,
                    "raw_implied_probability": round(raw_implied, 6),
                    "market_overround": round(implied_sum - 1.0, 6) if can_normalize else None,
                    "market_normalization_status": "normalized_across_observed_active_outcomes" if can_normalize else "unavailable_incomplete_active_prices",
                    "market_normalized_probability": round(normalized[outcome_id], 6) if outcome_id in normalized else None,
                    "probability_source": "bookmaker_market_normalization_only" if model_probability is None else "independent_event_model_plus_bookmaker_comparison",
                    "independent_model_probability": round(model_probability, 6) if model_probability is not None else None,
                    "model_validation_passed": validation_passed,
                    "model_validation": validation,
                    "model_edge_vs_market": round(model_probability - normalized[outcome_id], 6)
                        if model_probability is not None and outcome_id in normalized else None,
                    "model_expected_value": round(model_ev, 6) if model_ev is not None else None,
                    "opposing_outcomes": opposing,
                    "status": model_status,
                    "booking_eligible": False,
                })
    candidates.sort(key=lambda item: (-item["decimal_odds"], item["event"], item["market"]))
    return {
        "status": "research_candidates_built",
        "source_captured_at": snapshot.get("captured_at"),
        "odds_filter": {"minimum_decimal": MIN_ODDS, "maximum_decimal": MAX_ODDS},
        "market_scope": "all supported non-result markets in the supplied live snapshot",
        "candidate_count": len(candidates),
        "independent_model_estimate_count": model_available,
        "unvalidated_model_estimate_count": model_unvalidated,
        "market_consensus_only_count": market_only,
        "model_approved_count": 0,
        "booking_requests_made": 0,
        "wager_placed": False,
        "candidates": candidates,
        "notes": [
            "Raw implied probability is 1/decimal odds and includes bookmaker margin.",
            "Market-normalized probability is normalized across observed active outcomes only; it is a bookmaker-consensus benchmark, not an independent forecast.",
            "Independent model estimates are joined only on exact event, market, specifier and outcome identifiers.",
            "Unvalidated model estimates are diagnostic only; they cannot be described as qualified probabilities or used for booking.",
            "Opposing outcomes show their own prices, market-normalized probabilities and any exact-match independent model estimates.",
            "All existing sample-size, calibration, baseline, freshness and positive-EV gates remain mandatory.",
            "This report never approves selections, requests share codes or places wagers.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", default="data/sportybet-live-snapshot.json")
    parser.add_argument("--model-scan", default="data/non-result-market-scan.json")
    parser.add_argument("--output", default="data/deep-odds-research.json")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    model_scan = json.loads(Path(args.model_scan).read_text(encoding="utf-8")) if Path(args.model_scan).is_file() else {}
    report = build_candidates(snapshot, model_scan)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in (
        "status", "source_captured_at", "odds_filter", "market_scope",
        "candidate_count", "independent_model_estimate_count",
        "unvalidated_model_estimate_count", "market_consensus_only_count",
        "model_approved_count", "booking_requests_made", "wager_placed"
    )}, indent=2))


if __name__ == "__main__":
    main()
