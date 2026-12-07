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


def build_report(scan: dict[str, Any], fixture_feed: dict[str, Any] | None = None) -> dict[str, Any]:
    """Convert scanner output into one complete, display-ready prediction feed."""
    predictions: list[dict[str, Any]] = []

    for row in scan.get("research_only", []):
        if isinstance(row, dict):
            predictions.append({**row, "validation_status": _status(row), "is_bet": False})

    for row in scan.get("blocked_value_or_price", []):
        if isinstance(row, dict):
            predictions.append({**row, "validation_status": _status(row), "is_bet": False})

    # The scanner intentionally stores only exact identifiers for validation-passed
    # selections. Preserve those identifiers and probabilities; never invent fixture
    # names, prices, or outcomes that were not present in the source scan.
    for row in scan.get("approved_selections", []):
        if isinstance(row, dict):
            predictions.append({
                **row,
                "validation_status": "validation_passed",
                "is_bet": False,
                "display_note": "Passed model validation; this report does not place a bet.",
            })

    # Include fixture-driven model estimates when the bookmaker feed is unavailable.
    fixture_feed = fixture_feed or {}
    for row in fixture_feed.get("predictions", []):
        if isinstance(row, dict):
            predictions.append({**row, "is_bet": False})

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
    args = parser.parse_args()

    scan_path = Path(args.scan)
    if not scan_path.is_file():
        raise SystemExit(f"Market scan not found: {scan_path}")
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    fixture_path = Path(args.fixture_predictions)
    fixture_feed = json.loads(fixture_path.read_text(encoding="utf-8")) if fixture_path.is_file() else {}
    report = build_report(scan, fixture_feed)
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
