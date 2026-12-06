#!/usr/bin/env python3
"""Expert readiness audit for PredictiveWinning selection approval.

This is an audit/orchestration aid, not a prediction generator. It never changes
model gates, invents labels, lowers thresholds, or requests a SportyBet code.
It identifies the exact data, validation, price, and live-market blockers.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

FEATURES = {
    "corners": ("home_corners", "away_corners"),
    "cards": ("home_cards", "away_cards"),
    "first_half_goals": ("half_time_home_goals", "half_time_away_goals"),
}
MIN_LABELLED_HISTORY = 100
MIN_TEST = 50
MIN_CALIBRATION = 30
MAX_ECE = 0.05
MAX_DATA_AGE_DAYS = 365


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def audit_csv(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"available": False, "reason": f"CSV not found: {path}", "competitions": {}}
    by_comp: dict[str, list[dict[str, str]]] = defaultdict(list)
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"date", "competition", "home_team", "away_team"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV missing required columns: {', '.join(sorted(missing))}")
        for row_num, row in enumerate(reader, start=2):
            comp = (row.get("competition") or "").strip()
            if not comp:
                continue
            by_comp[comp].append(row)

    result: dict[str, Any] = {}
    for comp, rows in sorted(by_comp.items()):
        dates: list[date] = []
        for row in rows:
            try:
                dates.append(datetime.fromisoformat((row["date"] or "").replace("Z", "+00:00")).date())
            except ValueError:
                for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
                    try:
                        dates.append(datetime.strptime(row["date"], fmt).date())
                        break
                    except ValueError:
                        continue
        feature_stats = {}
        for feature, (home_key, away_key) in FEATURES.items():
            labelled = 0
            for row in rows:
                if row.get(home_key, "").strip() == "" or row.get(away_key, "").strip() == "":
                    continue
                try:
                    h, a = float(row[home_key]), float(row[away_key])
                except (TypeError, ValueError):
                    continue
                if h >= 0 and a >= 0:
                    labelled += 1
            feature_stats[feature] = {
                "labelled_matches": labelled,
                "minimum_history_met": labelled >= MIN_LABELLED_HISTORY,
            }
        first5 = sum(1 for row in rows if row.get("first5_goal", "").strip() in {"0", "1"})
        latest = max(dates).isoformat() if dates else None
        age = (date.today() - max(dates)).days if dates else None
        result[comp] = {
            "rows": len(rows),
            "distinct_dates": len(set(dates)),
            "latest_date": latest,
            "data_age_days": age,
            "fresh_within_365_days": age is not None and 0 <= age <= MAX_DATA_AGE_DAYS,
            "features": feature_stats,
            "first5_labelled_matches": first5,
        }
    return {"available": True, "competition_count": len(result), "competitions": result}


def audit_model_report(report: dict[str, Any] | None) -> dict[str, Any]:
    if not report:
        return {"available": False, "markets": {}, "reason": "No independent event model report found."}
    markets: dict[str, Any] = {}
    competitions = report.get("competition_metrics", {})
    for comp, metrics in competitions.items():
        for market_key, metric in metrics.items():
            if not isinstance(metric, dict) or "deployment_gate" not in metric:
                continue
            gate = metric["deployment_gate"]
            if isinstance(gate, dict) and "passed" in gate:
                markets[f"{comp}:{market_key}"] = {
                    "competition": comp,
                    "market": market_key,
                    "passed": gate.get("passed") is True,
                    "test_matches": gate.get("test_matches", 0),
                    "calibration_matches": gate.get("calibration_matches", 0),
                    "brier": gate.get("brier"),
                    "baseline_brier": gate.get("baseline_brier"),
                    "log_loss": gate.get("log_loss"),
                    "baseline_log_loss": gate.get("baseline_log_loss"),
                    "ece": gate.get("ece"),
                    "data_age_days": gate.get("data_age_days"),
                    "reasons": gate.get("reasons", []),
                }
            elif isinstance(gate, dict) and "first5_goal" in gate:
                markets[f"{comp}:first5_goal_yes_no"] = {
                    "competition": comp,
                    "market": "first5_goal_yes_no",
                    "passed": gate.get("first5_goal") is True,
                    "test_matches": gate.get("test_matches", 0),
                    "calibration_matches": metric.get("calibration_sample_count", 0),
                    "data_age_days": gate.get("data_age_days"),
                    "reasons": gate.get("reasons", []),
                }
    return {
        "available": True,
        "market_count": len(markets),
        "passed_count": sum(1 for item in markets.values() if item["passed"]),
        "markets": markets,
    }


def audit_live_scan(scan: dict[str, Any] | None) -> dict[str, Any]:
    if not scan:
        return {"available": False, "reason": "No live scanner report found."}
    return {
        "available": True,
        "captured_at": scan.get("captured_at"),
        "fixture_count": scan.get("fixture_count"),
        "approved_selection_count": scan.get("approved_selection_count", 0),
        "research_only_count": scan.get("research_only_count", 0),
        "blocked_value_or_price_count": scan.get("blocked_value_or_price_count", 0),
        "minimum_odds": scan.get("minimum_odds"),
        "research_blockers": dict(Counter(
            str(item.get("blocked_reason", "unspecified"))
            for item in scan.get("research_only", [])
        )),
        "price_value_blockers": dict(Counter(
            str(item.get("blocked_reason", "unspecified"))
            for item in scan.get("blocked_value_or_price", [])
        )),
        "booking_code_created": False,
    }


def build_actions(csv_audit: dict[str, Any], model_audit: dict[str, Any],
                  scan_audit: dict[str, Any], license_path: Path) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    if not license_path.is_file():
        actions.append({
            "priority": "critical",
            "action": "Supply a completed, evidence-backed data licence manifest before retraining.",
            "why": "Training/deployment rights cannot be assumed from public download access.",
        })
    if not csv_audit.get("available"):
        actions.append({
            "priority": "critical",
            "action": "Provide the approved historical event CSV.",
            "why": csv_audit.get("reason", "Historical labels are unavailable."),
        })
    else:
        for comp, info in csv_audit.get("competitions", {}).items():
            for feature, stat in info["features"].items():
                if not stat["minimum_history_met"]:
                    actions.append({
                        "priority": "high",
                        "action": f"Acquire more licensed {feature} labels for {comp}.",
                        "why": f'{stat["labelled_matches"]} labelled matches; minimum availability threshold is {MIN_LABELLED_HISTORY}.',
                    })
            if not info["fresh_within_365_days"]:
                actions.append({
                    "priority": "high",
                    "action": f"Refresh historical records for {comp}.",
                    "why": f'Data age is {info["data_age_days"]}; live eligibility requires data no older than {MAX_DATA_AGE_DAYS} days.',
                })
    if not model_audit.get("available"):
        actions.append({
            "priority": "high",
            "action": "Train the event model and generate an untouched chronological holdout report.",
            "why": model_audit.get("reason", "No model report exists."),
        })
    else:
        for item in model_audit.get("markets", {}).values():
            if not item["passed"]:
                actions.append({
                    "priority": "high",
                    "action": f'Resolve validation blockers for {item["competition"]} / {item["market"]}.',
                    "why": "; ".join(item.get("reasons") or ["Market gate did not pass."]),
                })
    if not scan_audit.get("available"):
        actions.append({
            "priority": "medium",
            "action": "Run the live SportyBet market scanner after model refresh.",
            "why": scan_audit.get("reason", "No live scan is available."),
        })
    elif scan_audit.get("approved_selection_count", 0) == 0:
        actions.append({
            "priority": "medium",
            "action": "Use the scanner's blocker breakdown to target only eligible competitions and prices.",
            "why": "No current live selection has passed every market-specific gate.",
        })
    if not actions:
        actions.append({
            "priority": "review",
            "action": "Review approved selections and request a share code only after confirming live IDs and odds.",
            "why": "Readiness audit found no outstanding configured blockers; SportyBet must still return a real shareCode.",
        })
    return actions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/licensed-event-results.csv"))
    parser.add_argument("--model-report", type=Path, default=Path("data/independent-event-report.json"))
    parser.add_argument("--live-scan", type=Path, default=Path("data/non-result-market-scan.json"))
    parser.add_argument("--license-manifest", type=Path, default=Path("data/data-license-manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("data/selection-readiness-audit.json"))
    args = parser.parse_args()

    csv_report = audit_csv(args.input)
    model_report = audit_model_report(read_json(args.model_report))
    live_report = audit_live_scan(read_json(args.live_scan))
    actions = build_actions(csv_report, model_report, live_report, args.license_manifest)
    result = {
        "audit_version": 1,
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "purpose": "Diagnose and improve genuine selection readiness; never bypass validation.",
        "historical_coverage": csv_report,
        "model_validation": model_report,
        "live_market_scan": live_report,
        "prioritised_actions": actions,
        "booking_code": {
            "created": False,
            "reason": "This audit never requests a booking code. A separate single-attempt request is allowed only for model-approved selections.",
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "competitions_audited": csv_report.get("competition_count", 0),
        "markets_audited": model_report.get("market_count", 0),
        "markets_passed": model_report.get("passed_count", 0),
        "live_approved_selections": live_report.get("approved_selection_count", 0),
        "next_action": actions[0]["action"] if actions else None,
        "booking_code_created": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
