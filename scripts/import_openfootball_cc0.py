#!/usr/bin/env python3
"""Normalize locally downloaded OpenFootball CC0 JSON into the model CSV schema.

Only observed fields are copied. Missing half-time, corner, card and first-five
labels remain blank; this importer never derives event labels from full-time scores.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

FIELDS = [
    "date", "competition", "home_team", "away_team",
    "home_goals", "away_goals",
    "half_time_home_goals", "half_time_away_goals",
    "home_corners", "away_corners", "home_cards", "away_cards",
    "first5_goal", "source_id", "source_url", "source_license",
    "source_file", "source_match_id",
]


def _score_pair(score: Any, key: str) -> tuple[Any, Any] | None:
    if not isinstance(score, dict):
        return None
    pair = score.get(key)
    if not isinstance(pair, list) or len(pair) != 2:
        return None
    try:
        values = [int(v) for v in pair]
    except (TypeError, ValueError):
        return None
    if any(v < 0 for v in values):
        return None
    return values[0], values[1]


def parse_dataset(path: Path, source_id: str = "openfootball/football.json") -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise ValueError(f"{path}: expected a football.json object with a matches array")
    competition = str(payload.get("name") or path.parent.name or path.stem).strip()
    rows = []
    for index, match in enumerate(payload["matches"]):
        if not isinstance(match, dict):
            continue
        date = str(match.get("date") or "").strip()
        home = str(match.get("team1") or match.get("home_team") or "").strip()
        away = str(match.get("team2") or match.get("away_team") or "").strip()
        if not date or not home or not away:
            continue
        score = match.get("score") or {}
        ft = _score_pair(score, "ft")
        ht = _score_pair(score, "ht")
        row = {field: "" for field in FIELDS}
        row.update({
            "date": date,
            "competition": competition,
            "home_team": home,
            "away_team": away,
            "home_goals": ft[0] if ft else "",
            "away_goals": ft[1] if ft else "",
            "half_time_home_goals": ht[0] if ht else "",
            "half_time_away_goals": ht[1] if ht else "",
            "source_id": source_id,
            "source_url": "https://github.com/openfootball/football.json",
            "source_license": "CC0-1.0",
            "source_file": path.as_posix(),
            "source_match_id": str(match.get("id") or f"{path.name}:{index}"),
        })
        rows.append(row)
    return rows


def import_tree(root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    files = sorted(root.rglob("*.json"))
    rows: list[dict[str, Any]] = []
    rejected = []
    for path in files:
        try:
            rows.extend(parse_dataset(path))
        except (ValueError, json.JSONDecodeError) as exc:
            rejected.append({"file": path.as_posix(), "reason": str(exc)})
    # Deduplicate by exact source match identity; do not merge ambiguous fixtures.
    seen = set()
    unique = []
    duplicates = 0
    for row in rows:
        key = (row["date"], row["competition"].casefold(),
               row["home_team"].casefold(), row["away_team"].casefold())
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(row)
    coverage = {
        "source": "OpenFootball football.json",
        "license": "CC0-1.0",
        "files_discovered": len(files),
        "files_rejected": rejected,
        "rows_imported": len(unique),
        "duplicate_rows_skipped": duplicates,
        "competitions": sorted({r["competition"] for r in unique}),
        "labels": {
            key: sum(1 for row in unique if row[key] != "")
            for key in ("home_goals", "half_time_home_goals", "home_corners",
                        "home_cards", "first5_goal")
        },
        "important_limit": (
            "OpenFootball fixture/results data does not supply corner, card or first-five "
            "event labels. Half-time goals are imported only when explicitly present."
        ),
    }
    return unique, coverage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/openfootball-cc0.csv"))
    parser.add_argument("--coverage", type=Path, default=Path("data/openfootball-cc0-coverage.json"))
    args = parser.parse_args()
    rows, coverage = import_tree(args.input_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    args.coverage.parent.mkdir(parents=True, exist_ok=True)
    args.coverage.write_text(json.dumps(coverage, indent=2), encoding="utf-8")
    print(json.dumps(coverage, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
