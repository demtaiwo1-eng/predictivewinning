"""Capture only SportyBet full-time 1X2 markets after provider restriction is cleared.

This command is intentionally double-locked. It must not be run while bizCode
19411/cooldown remains unresolved. It never creates booking codes or places bets.
"""
from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from predictivewinning.sportybet import SportyBetClient


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="data/sportybet-1x2-snapshot.json")
    parser.add_argument("--timeline-hours", type=int, default=168)
    parser.add_argument("--max-pages", type=int, default=100)
    parser.add_argument("--provider-cooldown-cleared", action="store_true",
                        help="Explicit operator confirmation that the SportyBet 19411 restriction has cleared.")
    args = parser.parse_args()
    if not args.provider_cooldown_cleared or os.getenv("SPORTYBET_BIZCODE_19411_CLEARED") != "1":
        raise SystemExit(
            "Blocked: do not request SportyBet while bizCode 19411/cooldown is unresolved. "
            "Both --provider-cooldown-cleared and SPORTYBET_BIZCODE_19411_CLEARED=1 are required."
        )
    snapshot = SportyBetClient().get_fixtures(
        timeline_hours=args.timeline_hours, max_pages=args.max_pages,
        page_size=100, market_ids=["1"],
    )
    if not snapshot.get("fixture_count"):
        raise SystemExit("No fixtures returned; preserving any previous snapshot.")
    market_count = sum(
        1 for fixture in snapshot.get("fixtures", [])
        for market in fixture.get("markets", [])
        if str(market.get("market_id")) == "1"
    )
    if not market_count:
        raise SystemExit("No market ID 1 records returned; preserving any previous snapshot.")
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    print(json.dumps({
        "fixture_count": snapshot["fixture_count"],
        "market_id_1_count": market_count,
        "captured_at": snapshot["captured_at"],
        "source": snapshot["source"],
        "wager_placed": False,
        "booking_code_created": False,
        "output": str(destination),
    }, indent=2))


if __name__ == "__main__":
    main()
