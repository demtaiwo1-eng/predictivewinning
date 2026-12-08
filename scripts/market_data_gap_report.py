#!/usr/bin/env python3
"""Build a licence-checked, competition-by-market historical data acquisition plan.

Counts observed labels only. It does not create/impute results or alter model gates.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from predictivewinning.data_licensing import validate_license_manifest

MARKETS = {
    "corners": ("home_corners", "away_corners", (7.5, 8.5, 9.5, 10.5)),
    "cards": ("home_cards", "away_cards", (2.5, 3.5, 4.5, 5.5)),
    "first_half_goals": ("half_time_home_goals", "half_time_away_goals", (0.5, 1.5)),
}
FIRST5 = "first5_goal"


def parse_date(value: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                pass
    return None


def valid_nonnegative(row: dict, key: str) -> bool:
    try:
        value = float(row.get(key, ""))
        return math.isfinite(value) and value >= 0
    except (TypeError, ValueError):
        return False


def build_gap_report(csv_path: Path) -> dict:
    if not csv_path.is_file():
        raise FileNotFoundError(f"Historical CSV not found: {csv_path}")
    grouped: dict[str, list[dict]] = defaultdict(list)
    seen = Counter()
    invalid_dates = 0
    with csv_path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"date", "competition", "home_team", "away_team"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError("CSV missing columns: " + ", ".join(sorted(missing)))
        for row in reader:
            comp = (row.get("competition") or "").strip()
            if not comp:
                continue
            key = tuple((row.get(k) or "").strip().casefold()
                        for k in ("date", "competition", "home_team", "away_team"))
            seen[key] += 1
            parsed = parse_date(row.get("date", ""))
            if parsed is None:
                invalid_dates += 1
            row["_parsed_date"] = parsed
            grouped[comp].append(row)

    competitions = {}
    for comp, rows in sorted(grouped.items()):
        valid_dates = [r["_parsed_date"] for r in rows if r["_parsed_date"]]
        latest = max(valid_dates) if valid_dates else None
        age = (date.today() - latest).days if latest else None
        market_data = {}
        for market, (home_key, away_key, lines) in MARKETS.items():
            labelled = sum(
                valid_nonnegative(r, home_key) and valid_nonnegative(r, away_key)
                for r in rows
            )
            label_dates = [
                r["_parsed_date"] for r in rows
                if r["_parsed_date"] is not None
                and valid_nonnegative(r, home_key) and valid_nonnegative(r, away_key)
            ]
            latest_label_date = max(label_dates) if label_dates else None
            label_age = (date.today() - latest_label_date).days if latest_label_date else None
            market_data[market] = {
                "labelled_matches": labelled,
                "latest_label_date": latest_label_date.isoformat() if latest_label_date else None,
                "data_age_days": label_age,
                "fresh_within_365_days": label_age is not None and 0 <= label_age <= 365,
                "thresholds_supported_by_same_labels": list(lines),
                "to_100_labelled": max(0, 100 - labelled),
                "to_250_labelled": max(0, 250 - labelled),
                "meets_rate_history_floor": labelled >= 100,
                "note": "250 is a planning target for roughly 50 test labels under a 60/20/20 split; actual dated splits and missing labels determine the real count.",
            }
        first5_dates = [
            r["_parsed_date"] for r in rows
            if r["_parsed_date"] is not None
            and str(r.get(FIRST5, "")).strip() in {"0", "1"}
        ]
        first5_count = len(first5_dates)
        latest_first5_date = max(first5_dates) if first5_dates else None
        first5_age = (date.today() - latest_first5_date).days if latest_first5_date else None
        competitions[comp] = {
            "fixture_rows": len(rows),
            "latest_label_date": latest.isoformat() if latest else None,
            "data_age_days": age,
            "fresh_within_365_days": age is not None and 0 <= age <= 365,
            "markets": market_data,
            "first5_goal": {
                "labelled_matches": first5_count,
                "latest_label_date": latest_first5_date.isoformat() if latest_first5_date else None,
                "data_age_days": first5_age,
                "fresh_within_365_days": first5_age is not None and 0 <= first5_age <= 365,
                "to_100_labelled": max(0, 100 - first5_count),
                "to_250_labelled": max(0, 250 - first5_count),
                "meets_rate_history_floor": first5_count >= 100,
                "note": "Requires independently sourced first-five-minute goal/no-goal labels, not half-time or full-time goals.",
            },
        }

    duplicates = sum(n - 1 for n in seen.values() if n > 1)
    return {
        "report_version": 1,
        "purpose": "Prioritise additional licensed market-specific historical labels without changing approval criteria.",
        "source_file": str(csv_path),
        "total_rows": sum(len(v) for v in grouped.values()),
        "competition_count": len(competitions),
        "duplicate_fixture_rows": duplicates,
        "invalid_date_rows": invalid_dates,
        "competitions": competitions,
        "guardrails": [
            "Counts are observations in the supplied CSV, not proof of source licensing.",
            "Never infer corners, cards, half-time scores or first-five labels from unrelated fields.",
            "A 250-label target is a planning estimate, not an approval guarantee.",
            "Final deployment still requires untouched chronological test performance, calibration, baseline comparisons, freshness and live market availability.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--license-manifest", type=Path, default=Path("docs/combined-noncommercial-license-manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("data/market-data-gap-report.json"))
    args = parser.parse_args()
    licence = validate_license_manifest(args.license_manifest)
    report = build_gap_report(args.input)
    report["licence_scope"] = licence["use_scope"]
    report["licence_source"] = licence["source_name"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "competitions": report["competition_count"],
        "rows": report["total_rows"],
        "duplicate_fixture_rows": report["duplicate_fixture_rows"],
        "licence_scope": licence["use_scope"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
