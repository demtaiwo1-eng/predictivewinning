"""Scan saved fixture/model/SportyBet snapshots; makes no network requests."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from predictivewinning.jackpot_pipeline import scan_jackpot_1x2


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture-feed", default="data/predictions.json")
    parser.add_argument("--model", default="data/jackpot-1x2-model.json")
    parser.add_argument("--sportybet-snapshot", default="data/sportybet-1x2-snapshot.json")
    parser.add_argument("--competition-aliases", default="data/sportybet-competition-aliases.json")
    parser.add_argument("--team-aliases", default="data/jackpot-team-aliases.json")
    parser.add_argument("--output", default="reports/jackpot-12-approval-report.json")
    args = parser.parse_args()
    fixture_feed = read_json(args.fixture_feed)
    model_artifact = read_json(args.model)
    alias_data = read_json(args.competition_aliases)
    team_alias_data = read_json(args.team_aliases)
    sportybet_path = Path(args.sportybet_snapshot)
    if sportybet_path.is_file():
        sportybet_snapshot = read_json(sportybet_path)
    else:
        sportybet_snapshot = {"source": "unavailable", "captured_at": None, "fixtures": []}
    result = scan_jackpot_1x2(
        fixture_feed=fixture_feed, model_artifact=model_artifact,
        sportybet_snapshot=sportybet_snapshot,
        sportybet_competition_aliases=alias_data.get("aliases", {}),
        team_aliases=team_alias_data.get("aliases", {}),
    )
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "fixture_count": result.get("fixture_count", 0),
        "provider_event_count": result.get("provider_event_count", 0),
        "approved_count": result["approved_count"],
        "jackpot_12_ready": result["jackpot_12_ready"],
        "blocker_count": len(result.get("blockers", [])) + len(result.get("blocked_candidates", [])),
        "wager_placed": result["wager_placed"],
        "booking_code_created": result["booking_code_created"],
        "output": str(destination),
    }, indent=2))


if __name__ == "__main__":
    main()
