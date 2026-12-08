"""Request one genuine non-staking SportyBet share code from approved model selections.

The adapter re-fetches live markets and validates every exact event/market/outcome.
This script does not log in, stake, access a wallet, or place a bet.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.sportybet import SportyBetClient, SportyBetError, validate_and_book


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selections", default="data/model-approved-selections.json")
    args = parser.parse_args()
    path = Path(args.selections)
    if not path.is_file():
        raise SystemExit(f"Approved selection file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    selections = data.get("selections", [])
    if not selections:
        print(json.dumps({
            "status": "no_model_approved_selections",
            "booking_code": None,
            "wager_placed": False,
            "message": "No selection passed the market-specific model gates. No SportyBet share request was sent.",
        }, indent=2))
        raise SystemExit(2)
    try:
        result = validate_and_book(SportyBetClient(), selections)
    except SportyBetError as exc:
        print(json.dumps({"status": "sportybet_error", "code": exc.code,
                          "message": str(exc), "booking_code": None, "wager_placed": False}, indent=2))
        raise SystemExit(1)
    print(json.dumps(result, indent=2))
    if result.get("status") != "sportybet_share_code_created":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
