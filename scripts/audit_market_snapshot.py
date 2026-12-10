"""Report only current odds that pass model gates, odds band and positive EV.

This is a research report. Manually supplied prices are not authenticated by this
program and are not automatically compatible with SportyBet identifiers.
"""
from __future__ import annotations
import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.build_kickoff_slips import candidate_rows, TZ


def build_audit(snapshot, now):
    rows = candidate_rows(snapshot, now)
    rows.sort(key=lambda row: (row["estimated_ev"], row["edge"]), reverse=True)
    groups = defaultdict(dict)
    for row in rows:
        key = (row["event_id"], row["market"], row["line"], row.get("source_bookmaker_id"))
        groups[key][row["selection"].casefold()] = row
    opposing = []
    for key, sides in groups.items():
        if "over" in sides or "under" in sides:
            over, under = sides.get("over"), sides.get("under")
            opposing.append({
                "event_id": key[0], "market": key[1], "line": key[2],
                "bookmaker_id": key[3],
                "over": over, "under": under,
                "both_sides_passed": bool(over and under),
                "higher_expected_value_side": (
                    "Over" if over and (not under or over["estimated_ev"] >= under["estimated_ev"])
                    else "Under" if under else None
                ),
            })
    return {
        "generated_at": now.astimezone(TZ).isoformat(),
        "source": snapshot.get("source"),
        "source_captured_at": snapshot.get("captured_at"),
        "season": snapshot.get("season"),
        "competition_coverage": snapshot.get("coverage", []),
        "odds_band": {"minimum": 2.00, "maximum": 4.00, "inclusive": True},
        "qualified_research_selection_count": len(rows),
        "qualified_research_selections": rows,
        "opposing_outcome_analysis": opposing,
        "booking_code": None,
        "booking_compatible": False,
        "share_code_generation_enabled": snapshot.get("booking_compatible") is True,
        "automatic_staking_enabled": False,
        "betting_use_authorized": snapshot.get("betting_use_authorized", False),
        "status": "research_only_source_and_sportybet_reconciliation_required",
        "wager_placed": False,
        "limitations": snapshot.get("limitations", []),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/manual-odds-snapshot.json")
    parser.add_argument("--output", default="data/keyless-qualified-research.json")
    parser.add_argument("--now", help="ISO timestamp with timezone; defaults to Africa/Lagos now")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.input).read_text(encoding="utf-8"))
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(TZ)
    if now.tzinfo is None:
        raise SystemExit("--now must include a timezone offset")
    report = build_audit(snapshot, now)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "coverage": report["competition_coverage"],
        "qualified_research_selection_count": report["qualified_research_selection_count"],
        "opposing_outcome_comparisons": len(report["opposing_outcome_analysis"]),
        "booking_compatible": False,
        "wager_placed": False,
        "output": args.output,
    }, indent=2))


if __name__ == "__main__":
    main()
