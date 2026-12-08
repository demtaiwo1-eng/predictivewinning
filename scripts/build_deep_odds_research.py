"""Build deep-odds research with bookmaker consensus and opposing-outcome analysis.

Bookmaker-implied probabilities are explicitly separated from independent model
estimates. This report is discovery only and can never approve or book a selection.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.sportybet_team_info import normalize_name

MIN_ODDS = 1.50
MAX_ODDS = 6.00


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


def _team_info_index(team_info):
    index = {}
    for row in (team_info or {}).get("records", []):
        event_id = str(row.get("event_id") or "")
        quality = row.get("data_quality") or {}
        if not event_id or quality.get("event_id_exact_match") is not True:
            continue
        index[event_id] = row
    return index


def _matching_team_info(fixture, index):
    row = index.get(str(fixture.get("event_id") or ""))
    if not row:
        return None
    if normalize_name(row.get("home")) != normalize_name(fixture.get("home")):
        return None
    if normalize_name(row.get("away")) != normalize_name(fixture.get("away")):
        return None
    return row


def build_candidates(
    snapshot: dict,
    model_scan: dict | None = None,
    team_info: dict | None = None,
) -> dict:
    candidates = []
    model_index = _model_index(model_scan or {})
    team_index = _team_info_index(team_info or {})
    matched_team_info = {}
    model_available = model_unvalidated = market_only = 0
    fixture_coverage = []
    market_coverage = []
    for fixture in snapshot.get("fixtures", []):
        event_id = str(fixture.get("event_id", ""))
        fixture_markets = fixture.get("markets", []) or []
        fixture_active_outcomes = [
            outcome
            for market in fixture_markets
            for outcome in (market.get("outcomes", []) or [])
            if outcome.get("active")
        ]
        fixture_priced_outcomes = [
            outcome for outcome in fixture_active_outcomes
            if _valid_odds(outcome.get("odds")) is not None
        ]
        fixture_band_outcomes = [
            outcome for outcome in fixture_priced_outcomes
            if MIN_ODDS <= _valid_odds(outcome.get("odds")) <= MAX_ODDS
        ]
        fixture_coverage.append({
            "event_id": event_id,
            "event": f'{fixture.get("home", "")} vs {fixture.get("away", "")}',
            "kickoff": fixture.get("kickoff"),
            "market_count": len(fixture_markets),
            "active_outcome_count": len(fixture_active_outcomes),
            "priced_active_outcome_count": len(fixture_priced_outcomes),
            "odds_in_research_band_count": len(fixture_band_outcomes),
            "markets_with_active_prices": sum(
                any(item.get("active") and _valid_odds(item.get("odds")) is not None
                    for item in (market.get("outcomes", []) or []))
                for market in fixture_markets
            ),
            "coverage_status": (
                "no_markets" if not fixture_markets else
                "no_active_prices" if not fixture_active_outcomes else
                "partial_active_prices" if len(fixture_priced_outcomes) < len(fixture_active_outcomes) else
                "priced"
            ),
        })
        team_info_row = _matching_team_info(fixture, team_index)
        if team_info_row:
            matched_team_info[event_id] = team_info_row
        for market in fixture_markets:
            market_id = str(market.get("market_id", ""))
            market_outcomes = market.get("outcomes", []) or []
            active_market_outcomes = [item for item in market_outcomes if item.get("active")]
            priced_market_outcomes = [
                item for item in active_market_outcomes
                if _valid_odds(item.get("odds")) is not None
            ]
            market_coverage.append({
                "event_id": event_id,
                "market_id": market_id,
                "market": market.get("name"),
                "specifier": market.get("specifier"),
                "active_outcome_count": len(active_market_outcomes),
                "priced_active_outcome_count": len(priced_market_outcomes),
                "coverage_status": (
                    "no_active_outcomes" if not active_market_outcomes else
                    "partial_active_prices" if len(priced_market_outcomes) < len(active_market_outcomes) else
                    "priced"
                ),
            })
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
                    "team_info_context_available": bool(team_info_row),
                    "team_info_context_status": "captured_context_only" if team_info_row else "not_captured_or_fixture_mismatch",
                    "booking_eligible": False,
                })
    candidates.sort(key=lambda item: (-item["decimal_odds"], item["event"], item["market"]))
    return {
        "status": "research_candidates_built",
        "source_captured_at": snapshot.get("captured_at"),
        "odds_filter": {"minimum_decimal": MIN_ODDS, "maximum_decimal": MAX_ODDS},
        "market_scope": "all supported non-result markets in the supplied live snapshot",
        "candidate_count": len(candidates),
        "fixture_odds_coverage": {
            "fixture_count": len(fixture_coverage),
            "fixtures_with_markets": sum(row["market_count"] > 0 for row in fixture_coverage),
            "fixtures_without_markets": sum(row["market_count"] == 0 for row in fixture_coverage),
            "fixtures_with_no_priced_active_outcomes": sum(row["priced_active_outcome_count"] == 0 for row in fixture_coverage),
            "total_markets_observed": sum(row["market_count"] for row in fixture_coverage),
            "total_active_outcomes_observed": sum(row["active_outcome_count"] for row in fixture_coverage),
            "total_priced_active_outcomes": sum(row["priced_active_outcome_count"] for row in fixture_coverage),
            "total_outcomes_in_research_odds_band": sum(row["odds_in_research_band_count"] for row in fixture_coverage),
            "market_coverage_status_counts": {
                status: sum(row["coverage_status"] == status for row in market_coverage)
                for status in ("priced", "partial_active_prices", "no_active_outcomes")
            },
            "per_fixture": fixture_coverage,
            "per_market": market_coverage,
            "policy": "variable_market_and_outcome_counts_are_expected; never pad, infer, or assume a fixed number of odds per fixture",
        },
        "independent_model_estimate_count": model_available,
        "unvalidated_model_estimate_count": model_unvalidated,
        "market_consensus_only_count": market_only,
        "team_info_context_count": len(matched_team_info),
        "team_info_context": {
            "records": list(matched_team_info.values()),
            "model_use": "context_only_not_a_probability_input",
            "training_use": "blocked_until_dates_match_ids_and_data_rights_are_verified",
        },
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
            "SportyBet team-information panels are attached as context only; recent-form cards have no visible dates or stable match IDs and are not training labels or calibrated model inputs.",
            "Team-information context cannot change independent probabilities, market validation, booking eligibility or share-code decisions.",
            "This report never approves selections, requests share codes or places wagers.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", default="data/sportybet-live-snapshot.json")
    parser.add_argument("--model-scan", default="data/non-result-market-scan.json")
    parser.add_argument("--team-info", default="data/sportybet-team-info.json")
    parser.add_argument("--output", default="data/deep-odds-research.json")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    model_scan = json.loads(Path(args.model_scan).read_text(encoding="utf-8")) if Path(args.model_scan).is_file() else {}
    team_info = json.loads(Path(args.team_info).read_text(encoding="utf-8")) if Path(args.team_info).is_file() else {}
    report = build_candidates(snapshot, model_scan, team_info)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in (
        "status", "source_captured_at", "odds_filter", "market_scope",
        "candidate_count", "fixture_odds_coverage", "independent_model_estimate_count",
        "unvalidated_model_estimate_count", "market_consensus_only_count",
        "team_info_context_count", "model_approved_count", "booking_requests_made", "wager_placed"
    )}, indent=2))


if __name__ == "__main__":
    main()
