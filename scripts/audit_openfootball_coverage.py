#!/usr/bin/env python3
"""Audit source competition/market coverage against the existing validation evidence.

This is a diagnostic only: it does not create market labels, map ambiguous
competition names, or change any deployment threshold.
"""
from __future__ import annotations
import argparse, csv, json
from collections import defaultdict
from pathlib import Path

MARKET_LABELS = {
    "full_time_goals": ("home_goals", "away_goals"),
    "first_half_goals": ("half_time_home_goals", "half_time_away_goals"),
    "corners": ("home_corners", "away_corners"),
    "cards": ("home_cards", "away_cards"),
}

def audit(path: Path) -> dict:
    counts = defaultdict(lambda: {"fixtures": 0, **{k: 0 for k in MARKET_LABELS}})
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            competition = (row.get("competition") or "").strip()
            if not competition:
                continue
            item = counts[competition]
            item["fixtures"] += 1
            for market, keys in MARKET_LABELS.items():
                item[market] += int(all(row.get(k) not in (None, "") for k in keys))
    return {
        "source_file": str(path),
        "competition_count": len(counts),
        "competitions": dict(sorted(counts.items())),
        "market_label_totals": {
            market: sum(v[market] for v in counts.values()) for market in MARKET_LABELS
        },
        "limitations": [
            "Fixture count is not the same as labelled-market sample size.",
            "Full-time results do not validate corners, cards or first-half markets.",
            "Competition aliases require a reviewed, unambiguous mapping to a SportyBet competition.",
            "SportyBet live odds and exact market identifiers must be independently reconciled.",
            "Existing holdout, calibration, freshness, Brier, log-loss and ECE thresholds remain unchanged."
        ]
    }

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    a=p.parse_args()
    report=audit(a.input)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main()
