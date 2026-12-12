"""Train the independent competition-scoped Jackpot 1X2 model."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from predictivewinning.data_licensing import validate_license_manifest
from predictivewinning.jackpot_1x2 import load_1x2_matches, train_1x2_models, write_artifact


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Licensed historical scoreline CSV")
    parser.add_argument("--license-manifest", required=True)
    parser.add_argument("--report", default="data/jackpot-1x2-validation-report.json")
    parser.add_argument("--model", default="data/jackpot-1x2-model.json")
    parser.add_argument("--unlabelled-quarantine", default="data/jackpot-1x2-unlabelled-quarantine.json")
    args = parser.parse_args()
    licence = validate_license_manifest(args.license_manifest)
    rows = load_1x2_matches(args.input, quarantine_path=args.unlabelled_quarantine)
    quarantine = json.loads(Path(args.unlabelled_quarantine).read_text(encoding="utf-8"))
    result = train_1x2_models(rows)
    result["unlabelled_rows_quarantined"] = quarantine["quarantined_unlabelled_rows"]
    result["identical_duplicates_consolidated"] = quarantine["consolidated_identical_duplicates"]
    result["conflicting_fixtures_quarantined"] = quarantine["quarantined_conflicting_fixtures"]
    result["unlabelled_quarantine_report"] = args.unlabelled_quarantine
    result["licence"] = {
        "source_name": licence["source_name"],
        "source_url": licence["source_url"],
        "license": licence["license"],
        "license_evidence_url": licence["license_evidence_url"],
        "use_scope": licence["use_scope"],
        "accessed_on": licence["accessed_on"],
        "attribution_text": licence["attribution_text"],
    }
    result["input_rows"] = len(rows)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    write_artifact(args.model, result)
    print(json.dumps({
        "input_rows": len(rows),
        "unlabelled_rows_quarantined": quarantine["quarantined_unlabelled_rows"],
        "identical_duplicates_consolidated": quarantine["consolidated_identical_duplicates"],
        "conflicting_fixtures_quarantined": quarantine["quarantined_conflicting_fixtures"],
        "competitions": len(result["competitions"]),
        "eligible_competitions": result["eligible_competitions"],
        "report": str(report_path),
        "model": args.model,
    }, indent=2))


if __name__ == "__main__":
    main()
