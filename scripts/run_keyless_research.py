"""Run the existing independent model and odds-band gates on a supplied snapshot."""
from __future__ import annotations
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.audit_market_snapshot import build_audit, TZ


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/manual-odds-snapshot.json")
    parser.add_argument("--output", default="data/keyless-qualified-research.json")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.input).read_text(encoding="utf-8"))
    report = build_audit(snapshot, datetime.now(TZ))
    report["status"] = "keyless_manual_data_research_only"
    report["api_key_required"] = False
    report["booking_compatible"] = False
    report["share_code_generation_enabled"] = False
    report["automatic_staking_enabled"] = False
    report["booking_code"] = None
    report["wager_placed"] = False
    report["limitations"] = list(report.get("limitations", [])) + snapshot.get("limitations", [])
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "qualified_selection_count": report["qualified_research_selection_count"],
        "opposing_outcome_comparisons": len(report["opposing_outcome_analysis"]),
        "api_key_required": False,
        "booking_compatible": False,
        "wager_placed": False,
        "output": args.output,
    }, indent=2))


if __name__ == "__main__":
    main()
