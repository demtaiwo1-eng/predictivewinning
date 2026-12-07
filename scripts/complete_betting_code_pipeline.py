"""Final fail-closed gate between live market research and a SportyBet share code.

Consumes the exact snapshot and scan produced by the live pipeline, independently
reconciles prices/identities, intersects scanner-approved legs with exact live
validation, and optionally requests a non-staking share code. Never stakes.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_deep_odds_research import build_candidates
from scripts.validate_market_prices import validate


def selection_key(row: dict) -> tuple[str, str, str, str]:
    return (
        str(row.get("event_id") or ""),
        str(row.get("market_id") or ""),
        "" if row.get("specifier") in (None, "") else str(row.get("specifier")),
        str(row.get("outcome_id") or ""),
    )


def eligible_approved_selections(scan: dict, validation: dict) -> list[dict]:
    """Return only scanner-approved selections that pass exact live validation."""
    allowed = {
        (
            str(row.get("event_id") or ""),
            str(row.get("market_id") or ""),
            "" if row.get("specifier") in (None, "") else str(row.get("specifier")),
            str(row.get("outcome_id") or ""),
        )
        for row in validation.get("selections", [])
        if row.get("eligible_for_share_code") is True
    }
    result = []
    seen = set()
    for row in scan.get("approved_selections", []):
        key = selection_key(row)
        if not all(key) or key not in allowed or key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def run(args) -> dict:
    snapshot_path = Path(args.snapshot)
    scan_path = Path(args.scan)
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    scan = json.loads(scan_path.read_text(encoding="utf-8"))

    research = build_candidates(snapshot, scan)
    validation = validate(snapshot, scan)
    eligible = eligible_approved_selections(scan, validation)

    report = {
        "status": "research_complete_no_share_code_requested",
        "snapshot_captured_at": snapshot.get("captured_at"),
        "fixture_count": snapshot.get("fixture_count", len(snapshot.get("fixtures", []))),
        "feed_error": snapshot.get("feed_error"),
        "deep_odds_candidate_count": research.get("candidate_count", 0),
        "independent_model_estimate_count": research.get("independent_model_estimate_count", 0),
        "unvalidated_model_estimate_count": research.get("unvalidated_model_estimate_count", 0),
        "bookmaker_consensus_only_count": research.get("market_consensus_only_count", 0),
        "scanner_approved_count": len(scan.get("approved_selections", [])),
        "exact_live_eligible_count": validation.get("eligible_selection_count", 0),
        "intersection_eligible_count": len(eligible),
        "share_code_requested": False,
        "share_code": None,
        "wager_placed": False,
        "blockers": [],
    }

    if snapshot.get("feed_error"):
        report["status"] = "blocked_live_feed_error"
        report["blockers"].append("SportyBet live feed reported an upstream error.")
    if not snapshot.get("fixtures"):
        report["status"] = "blocked_empty_live_fixture_snapshot"
        report["blockers"].append("No current fixtures were captured; stale data is not reused.")
    if not eligible:
        report["blockers"].append(
            "No selection passed both the independent model gate and exact live market/price reconciliation."
        )

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.approved_output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.approved_output).write_text(
        json.dumps({"selections": eligible}, indent=2), encoding="utf-8"
    )
    Path(args.research_output).write_text(json.dumps(research, indent=2), encoding="utf-8")
    Path(args.validation_output).write_text(json.dumps(validation, indent=2), encoding="utf-8")

    if args.request_share_code:
        if report["blockers"]:
            report["status"] = "blocked_no_share_code_requested"
        else:
            report["share_code_requested"] = True
            command = [
                sys.executable, str(ROOT / "scripts" / "request_share_code.py"),
                "--selections", str(Path(args.approved_output)),
            ]
            completed = subprocess.run(
                command, cwd=ROOT, text=True, capture_output=True, check=False
            )
            try:
                share_result = json.loads(completed.stdout)
            except json.JSONDecodeError:
                share_result = {
                    "status": "share_code_request_failed",
                    "message": "Share-code command returned no valid JSON.",
                    "stdout": completed.stdout[-4000:],
                    "stderr": completed.stderr[-4000:],
                }
            report["share_code_result"] = share_result
            if completed.returncode == 0 and share_result.get("status") == "sportybet_share_code_created":
                report["share_code"] = share_result.get("booking_code")
                report["status"] = "sportybet_share_code_created"
            else:
                # Never expose a code as usable when SportyBet reports a leg mismatch.
                report["share_code"] = None
            else:
                report["status"] = "share_code_not_created"
                report["blockers"].append(
                    "SportyBet or the second live validation did not confirm a genuine share code."
                )

    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="data/sportybet-live-snapshot.json")
    parser.add_argument("--scan", default="data/non-result-market-scan.json")
    parser.add_argument("--output", default="data/betting-code-readiness.json")
    parser.add_argument("--research-output", default="data/deep-odds-research.json")
    parser.add_argument("--validation-output", default="data/market-price-validation.json")
    parser.add_argument("--approved-output", default="data/live-eligible-selections.json")
    parser.add_argument(
        "--request-share-code", action="store_true",
        help="Explicitly request a non-staking share code if every gate passes.",
    )
    args = parser.parse_args()
    try:
        report = run(args)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({
            "status": "pipeline_error_fail_closed",
            "error": str(exc),
            "share_code": None,
            "share_code_requested": False,
            "wager_placed": False,
        }, indent=2))
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["status"] in (
        "research_complete_no_share_code_requested",
        "sportybet_share_code_created",
    ) else 2


if __name__ == "__main__":
    raise SystemExit(main())
