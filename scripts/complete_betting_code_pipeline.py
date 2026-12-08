"""Final fail-closed gate between live market research and a SportyBet share code.

This script reconciles exact event/market/specifier/outcome IDs, current prices,
market-model approvals and freshness. It only requests a non-staking share code
when explicitly asked and every check passes. It never places a wager.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_deep_odds_research import build_candidates
from scripts.validate_market_prices import validate
from scripts.run_expert_panel import review_selections


def selection_key(row: dict) -> tuple[str, str, str, str]:
    """Canonical exact identity; an empty specifier is valid for unsplit markets."""
    return (
        str(row.get("event_id") or ""),
        str(row.get("market_id") or ""),
        "" if row.get("specifier") in (None, "") else str(row.get("specifier")),
        str(row.get("outcome_id") or ""),
    )


def eligible_approved_selections(scan: dict, validation: dict) -> list[dict]:
    """Intersect scanner approvals with exact live validation, without losing valid empty specifiers."""
    allowed = {
        selection_key(row)
        for row in validation.get("selections", [])
        if row.get("eligible_for_share_code") is True
        and selection_key(row)[0] and selection_key(row)[1] and selection_key(row)[3]
    }
    result: list[dict] = []
    seen = set()
    for row in scan.get("approved_selections", []):
        key = selection_key(row)
        if not (key[0] and key[1] and key[3]) or key not in allowed or key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def summarize_live_model_coverage(snapshot: dict, scan: dict) -> dict:
    """Expose whether validated market models actually overlap the current live fixtures."""
    fixtures_by_competition = Counter(
        str(row.get("league") or "Unknown")
        for row in snapshot.get("fixtures", [])
    )
    estimates_by_competition = defaultdict(int)
    passed_by_competition = defaultdict(int)
    blocker_counts = Counter()
    rows = list(scan.get("research_only", [])) + list(scan.get("approved_selections", []))
    for row in rows:
        competition = str(row.get("competition") or "Unknown")
        gate = row.get("model_validation")
        if not isinstance(gate, dict):
            continue
        estimates_by_competition[competition] += 1
        if gate.get("passed") is True:
            passed_by_competition[competition] += 1
        else:
            for reason in gate.get("reasons") or [row.get("blocked_reason", "model gate not passed")]:
                blocker_counts[str(reason)] += 1
    live_competitions = sorted(fixtures_by_competition)
    validated_live_competitions = sorted(
        competition for competition, count in passed_by_competition.items() if count > 0
    )
    return {
        "live_competitions": live_competitions,
        "live_fixture_counts_by_competition": dict(sorted(fixtures_by_competition.items())),
        "model_estimates_by_competition": dict(sorted(estimates_by_competition.items())),
        "validated_model_estimates_by_competition": dict(sorted(passed_by_competition.items())),
        "validated_live_competitions": validated_live_competitions,
        "validated_live_model_estimate_count": sum(passed_by_competition.values()),
        "model_gate_blocker_counts": dict(blocker_counts.most_common()),
        "has_validated_live_competition_overlap": bool(validated_live_competitions),
    }


def _write_json(path: str | Path, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def run(args) -> dict:
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    scan = json.loads(Path(args.scan).read_text(encoding="utf-8"))

    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("fixtures"), list):
        raise ValueError("Live snapshot must be an object containing a fixtures array.")
    if not isinstance(scan, dict):
        raise ValueError("Market scan must be a JSON object.")

    research = build_candidates(snapshot, scan)
    validation = validate(snapshot, scan)
    exact_eligible = eligible_approved_selections(scan, validation)
    panel = review_selections(exact_eligible)
    eligible = panel["approved_selections"]
    live_model_coverage = summarize_live_model_coverage(snapshot, scan)

    report = {
        "status": "research_complete_no_share_code_requested",
        "snapshot_captured_at": snapshot.get("captured_at"),
        "fixture_count": snapshot.get("fixture_count", len(snapshot.get("fixtures", []))),
        "feed_error": snapshot.get("feed_error"),
        "deep_odds_candidate_count": research.get("candidate_count", 0),
        "independent_model_estimate_count": research.get("independent_model_estimate_count", 0),
        "unvalidated_model_estimate_count": research.get("unvalidated_model_estimate_count", 0),
        "bookmaker_consensus_only_count": research.get("market_consensus_only_count", 0),
        "live_model_coverage": live_model_coverage,
        "scanner_approved_count": len(scan.get("approved_selections", [])),
        "exact_live_eligible_count": validation.get("eligible_selection_count", 0),
        "intersection_eligible_count": len(exact_eligible),
        "expert_panel_size": panel["panel_size"],
        "expert_panel_reviewed_count": panel["reviewed_selection_count"],
        "expert_panel_passed_count": panel["panel_passed_count"],
        "expert_panel": panel,
        "selection_limit": 12,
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
    if not live_model_coverage["has_validated_live_competition_overlap"]:
        report["blockers"].append(
            "No current SportyBet competition has a passing competition-specific independent model gate."
        )
    if not exact_eligible:
        report["blockers"].append(
            "No selection passed both the independent model gate and exact live market/price reconciliation."
        )
    elif not eligible:
        report["blockers"].append(
            "No exact-live-eligible selection passed all four 10-reviewer specialist teams in the 40-perspective panel."
        )

    _write_json(args.approved_output, {"selections": eligible})
    _write_json(args.research_output, research)
    _write_json(args.validation_output, validation)

    if args.request_share_code:
        if report["blockers"]:
            report["status"] = "blocked_no_share_code_requested"
        else:
            command = [
                sys.executable,
                str(ROOT / "scripts" / "request_share_code.py"),
                "--selections",
                str(Path(args.approved_output)),
            ]
            # This is a single explicit non-staking share request. The adapter does
            # a second live fetch and never retries its POST.
            report["share_code_requested"] = True
            completed = subprocess.run(
                command, cwd=ROOT, text=True, capture_output=True, check=False
            )
            try:
                share_result = json.loads(completed.stdout)
            except (json.JSONDecodeError, TypeError):
                share_result = {
                    "status": "share_code_request_failed",
                    "message": "Share-code command returned no valid JSON.",
                    "stdout": (completed.stdout or "")[-4000:],
                    "stderr": (completed.stderr or "")[-4000:],
                }
            report["share_code_result"] = share_result

            if (
                completed.returncode == 0
                and share_result.get("status") == "sportybet_share_code_created"
                and share_result.get("booking_code")
            ):
                report["share_code"] = share_result["booking_code"]
                report["status"] = "sportybet_share_code_created"
            else:
                # Never expose a code if SportyBet rejects the request, a second
                # validation fails, or the returned selection set is mismatched.
                report["share_code"] = None
                report["status"] = "share_code_not_created"
                report["blockers"].append(
                    "SportyBet or the second live validation did not confirm a usable genuine share code."
                )

    report["wager_placed"] = False
    _write_json(args.output, report)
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
        "--request-share-code",
        action="store_true",
        help="Explicitly request a non-staking share code if every gate passes.",
    )
    args = parser.parse_args()
    try:
        report = run(args)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        report = {
            "status": "pipeline_error_fail_closed",
            "error": str(exc),
            "share_code": None,
            "share_code_requested": False,
            "wager_placed": False,
        }
        _write_json(args.output, report)
        print(json.dumps(report, indent=2))
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["status"] in (
        "research_complete_no_share_code_requested",
        "sportybet_share_code_created",
    ) else 2


if __name__ == "__main__":
    raise SystemExit(main())
