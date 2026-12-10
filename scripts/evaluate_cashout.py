#!/usr/bin/env python3
"""Evaluate a user-exported SportyBet cash-out offer; never accepts it."""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from predictivewinning.cashout import evaluate_cashout

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="JSON containing one current cash-out offer")
    parser.add_argument("--output", default="data/cashout-evaluation.json")
    args = parser.parse_args()
    result = evaluate_cashout(json.loads(Path(args.input).read_text(encoding="utf-8")))
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
