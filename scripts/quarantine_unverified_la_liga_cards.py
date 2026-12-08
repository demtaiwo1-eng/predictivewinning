#!/usr/bin/env python3
"""Quarantine La Liga card labels whose field-level provider rights are unverified.

Other independently observed fields in each match row are preserved. No
missing card value is converted to zero and no source candidate is admitted.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

TARGET_COMPETITIONS = {"ESP_1_la-liga", "La Liga", "Spanish La Liga"}
CARD_FIELDS = ("home_cards", "away_cards")


def quarantine(input_path: Path, output_path: Path, report_path: Path) -> dict:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    quarantined = []
    partial = 0
    total = 0
    with input_path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        fields = reader.fieldnames or []
        missing = set(("date", "competition", "home_team", "away_team", *CARD_FIELDS)) - set(fields)
        if missing:
            raise ValueError("Input CSV missing required fields: " + ", ".join(sorted(missing)))
        rows = []
        for row in reader:
            total += 1
            competition = str(row.get("competition") or "").strip()
            if competition in TARGET_COMPETITIONS:
                has_any = any(str(row.get(k) or "").strip() for k in CARD_FIELDS)
                has_both = all(str(row.get(k) or "").strip() for k in CARD_FIELDS)
                if has_any:
                    if not has_both:
                        partial += 1
                    quarantined.append({
                        "date": row.get("date", ""),
                        "competition": competition,
                        "home_team": row.get("home_team", ""),
                        "away_team": row.get("away_team", ""),
                    })
                    row["home_cards"] = ""
                    row["away_cards"] = ""
            rows.append(row)
    with output_path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "report_version": 1,
        "competition": "ESP_1_la-liga",
        "market": "cards",
        "input_rows": total,
        "quarantined_la_liga_card_rows": len(quarantined),
        "quarantined_partial_card_rows": partial,
        "admitted_la_liga_card_rows": 0,
        "reason": "The exact upstream provider for the card fields and its ML-training/derived-model rights are not verified.",
        "quarantined_fixtures": quarantined,
        "output_training_csv": str(output_path),
        "model_approval_gates_changed": False,
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(quarantine(args.input, args.output, args.report), indent=2))


if __name__ == "__main__":
    main()
