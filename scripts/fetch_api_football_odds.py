"""Fetch independently sourced bookmaker odds for the five validated competitions."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from predictivewinning.api_football_odds import APIFootballClient, SEASON


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, default=SEASON)
    parser.add_argument("--pages-per-league", type=int, default=20)
    parser.add_argument("--output", default="data/api-football-odds-snapshot.json")
    args = parser.parse_args()
    snapshot = APIFootballClient().fetch_all(args.season, args.pages_per_league)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "research_odds_snapshot_captured",
        "coverage": snapshot["coverage"],
        "fixture_count": snapshot["fixture_count"],
        "booking_compatible": False,
        "betting_use_authorized": snapshot["betting_use_authorized"],
        "output": args.output,
    }, indent=2))


if __name__ == "__main__":
    main()
