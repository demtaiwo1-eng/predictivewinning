"""Publish every scanned market estimate with an honest validation status.

This is a reporting step only: it never places bets, requests share codes, or changes
model thresholds. Predictions that fail validation remain visible as research-only.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _status(row: dict[str, Any], passed: bool = False) -> str:
    if passed:
        return "validation_passed"
    if row.get("blocked_reason"):
        reason = str(row["blocked_reason"]).casefold()
        if "price" in reason or "expected value" in reason or "odds" in reason:
            return "blocked_price_or_value"
    return "validation_pending"


def build_report(scan: dict[str, Any], fixture_feed: dict[str, Any] | None = None,
                 market_validation: dict[str, Any] | None = None) -> dict[str, Any]:
    """Publish live-price research separately from fixture-only estimates and approved picks."""
    predictions: list[dict[str, Any]] = []
    market_validation = market_validation or {}
    validation_index = {
        (str(row.get("event_id") or ""), str(row.get("market_id") or ""),
         str(row.get("specifier") or "").strip(), str(row.get("outcome_id") or "")): row
        for row in market_validation.get("selections", []) if isinstance(row, dict)
    }

    def enrich(row: dict[str, Any], tier: str) -> dict[str, Any]:
        key = (str(row.get("event_id") or ""), str(row.get("market_id") or ""),
               str(row.get("specifier") or "").strip(), str(row.get("outcome_id") or ""))
        audit = validation_index.get(key)
        item = {**row, "availability_tier": tier, "is_bet": False}
        item.setdefault("validation_status", "validation_pending")
        if audit:
            item["market_integrity_passed"] = bool(audit.get("market_integrity_passed"))
            item["exact_live_price"] = audit.get("captured_odds") if audit.get("market_integrity_passed") else None
            item["market_blockers"] = [reason for reason in audit.get("blockers", [])
                                       if reason not in ("historical model validation gate has not passed",
                                                         "expected value is not positive at captured price")]
            item["model_validation_passed"] = bool(audit.get("model_validation_passed"))
            item["positive_expected_value"] = bool(audit.get("positive_expected_value"))
            item["eligible_for_share_code"] = bool(audit.get("eligible_for_share_code"))
            if item["market_integrity_passed"] and not item["model_validation_passed"]:
                item["validation_status"] = "live_price_research_only"
                ev_note = "positive expected value at captured price" if item["positive_expected_value"] else "no positive expected value at captured price"
                item["display_note"] = "Exact current market and price matched; historical model gate has not passed; " + ev_note + ". Research only."
            elif not item["market_integrity_passed"]:
                item["validation_status"] = "blocked_live_market"
                item["display_note"] = "Live market integrity check failed; do not use this price."
        else:
            item["market_integrity_passed"] = False
            item["exact_live_price"] = None
            item["eligible_for_share_code"] = False
            item["model_validation_passed"] = bool((row.get("model_validation") or {}).get("passed"))
            if tier == "fixture_estimate" or not row.get("market_id") or not row.get("outcome_id"):
                item["availability_tier"] = "fixture_estimate"
                item["display_note"] = "Fixture-only model estimate. No verified bookmaker price is available."
            else:
                item["availability_tier"] = "live_market_unverified"
                item["display_note"] = "A bookmaker candidate exists, but exact live-price reconciliation is unavailable. Do not use as a current price."
        return item

    for row in scan.get("research_only", []):
        if isinstance(row, dict):
            predictions.append(enrich({**row, "validation_status": _status(row)}, "live_market_research"))

    for row in scan.get("blocked_value_or_price", []):
        if isinstance(row, dict):
            predictions.append(enrich({**row, "validation_status": _status(row)}, "live_market_research"))

    # The scanner intentionally stores only exact identifiers for validation-passed
    # selections. Preserve those identifiers and probabilities; never invent fixture
    # names, prices, or outcomes that were not present in the source scan.
    for row in scan.get("approved_selections", []):
        if isinstance(row, dict):
            predictions.append(enrich({
                **row,
                "validation_status": "validation_passed",
                "display_note": "Passed model validation; this report does not place a bet.",
            }, "approved_candidate"))

    # Include fixture-driven model estimates when the bookmaker feed is unavailable.
    fixture_feed = fixture_feed or {}
    for row in fixture_feed.get("predictions", []):
        if isinstance(row, dict):
            predictions.append(enrich(row, "fixture_estimate"))

    # De-duplicate by fixture + market + outcome in case an upstream feed repeats rows.
    unique: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in predictions:
        key = (
            str(item.get("event_id", "")),
            str(item.get("market_id") or item.get("model_market_key") or item.get("market_name") or ""),
            str(item.get("outcome_id") or item.get("selection") or ""),
        )
        unique[key] = item
    predictions = list(unique.values())

    predictions.sort(key=lambda item: (
        str(item.get("kickoff") or ""),
        str(item.get("competition") or ""),
        str(item.get("home_team") or ""),
        str(item.get("market_name") or item.get("model_market_key") or ""),
    ))
    counts: dict[str, int] = {}
    for item in predictions:
        key = item["validation_status"]
        counts[key] = counts.get(key, 0) + 1

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": scan.get("source"),
        "source_error": scan.get("source_error"),
        "captured_at": scan.get("captured_at"),
        "fixture_count": max(int(scan.get("fixture_count", 0) or 0), int(fixture_feed.get("fixture_count", 0) or 0)),
        "fixtures": fixture_feed.get("fixtures", []),
        "market_data_available": bool(scan.get("source") and "SportyBet" in str(scan.get("source")) and scan.get("fixture_count", 0)),
        "prediction_count": len(predictions),
        "status_counts": counts,
        "validation_policy": {
            "thresholds_changed": False,
            "failed_predictions_hidden": False,
            "unvalidated_predictions_are_bets": False,
        },
        "predictions": predictions,
        "booking": {
            "attempted": False,
            "share_code_requested": False,
            "wager_placed": False,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan", default="data/non-result-market-scan.json")
    parser.add_argument("--output", default="data/predictions.json")
    parser.add_argument("--fixture-predictions", default="data/fixture-predictions.json")
    parser.add_argument("--market-validation", default="data/market-price-validation.json")
    args = parser.parse_args()

    scan_path = Path(args.scan)
    if not scan_path.is_file():
        raise SystemExit(f"Market scan not found: {scan_path}")
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    fixture_path = Path(args.fixture_predictions)
    fixture_feed = json.loads(fixture_path.read_text(encoding="utf-8")) if fixture_path.is_file() else {}
    validation_path = Path(args.market_validation)
    market_validation = json.loads(validation_path.read_text(encoding="utf-8")) if validation_path.is_file() else {}
    report = build_report(scan, fixture_feed, market_validation)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "prediction_feed_published",
        "output": str(output),
        "prediction_count": report["prediction_count"],
        "status_counts": report["status_counts"],
        "booking_attempted": False,
        "fixture_count": report["fixture_count"],
    }, indent=2))


if __name__ == "__main__":
    main()


def test_fixture_predictions_are_merged_without_inventing_odds_or_booking_codes():
    scan = {
        "source": "SportyBet public web feed (temporarily unavailable)",
        "fixture_count": 0,
        "approved_selections": [],
        "research_only": [],
        "blocked_value_or_price": [],
        "booking_code": None,
    }
    fixture_feed = {
        "fixture_count": 1,
        "fixtures": [{"event_id": "123", "home": "Home", "away": "Away"}],
        "predictions": [{
            "event_id": "123", "home_team": "Home", "away_team": "Away",
            "market_name": "Corners over 8.5", "model_probability": 0.61,
            "validation_status": "validation_pending", "odds": None,
            "market_id": None, "outcome_id": None,
        }],
    }
    report = build_report(scan, fixture_feed)
    assert report["fixture_count"] == 1
    assert report["fixtures"][0]["event_id"] == "123"
    assert report["prediction_count"] == 1
    assert report["predictions"][0]["odds"] is None
    assert report["booking"]["share_code_requested"] is False
