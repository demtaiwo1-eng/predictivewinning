#!/usr/bin/env python3
"""Fetch a pinned League One public snapshot for provenance/coverage audit only.

This collector does NOT grant training permission. Its output is deliberately
tagged as open_matchday and is rejected by the current ML source registry.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import urllib.request
from datetime import date
from pathlib import Path

DEFAULT_COMMIT = "4058ac3f9bb03328836358dc5bfce637e71b0caf"
REPOSITORY = "https://github.com/oladeeayo/open-matchday"
RAW_URL = (
    "https://raw.githubusercontent.com/oladeeayo/open-matchday/"
    "{commit}/data/ENG_3_league-one/results_2627.csv"
)
FIELDS = [
    "date", "competition", "home_team", "away_team",
    "home_cards", "away_cards", "cards_source_id",
    "cards_source_url", "cards_definition",
]
CARD_COLUMNS = ("home_yellow", "away_yellow", "home_red", "away_red")


def valid_count(value: str) -> bool:
    try:
        number = float(value)
        return number >= 0 and number.is_integer()
    except (TypeError, ValueError):
        return False


def normalize_rows(csv_text: str) -> tuple[list[dict], dict]:
    reader = csv.DictReader(io.StringIO(csv_text))
    required = {"date", "home", "away", *CARD_COLUMNS}
    missing = required - set(reader.fieldnames or [])
    if missing:
        raise ValueError("Upstream CSV missing columns: " + ", ".join(sorted(missing)))
    candidates = []
    invalid = 0
    for row in reader:
        values = [row.get(k, "") for k in CARD_COLUMNS]
        if not all(valid_count(v) for v in values):
            invalid += 1
            continue
        try:
            parsed = date.fromisoformat((row.get("date") or "").strip())
        except ValueError:
            invalid += 1
            continue
        home, away = (row.get("home") or "").strip(), (row.get("away") or "").strip()
        if not home or not away:
            invalid += 1
            continue
        candidates.append({
            "date": parsed.isoformat(),
            "competition": "ENG_3_league-one",
            "home_team": home,
            "away_team": away,
            "home_cards": sum(int(float(row[k])) for k in ("home_yellow", "home_red")),
            "away_cards": sum(int(float(row[k])) for k in ("away_yellow", "away_red")),
            "cards_source_id": "open_matchday",
            "cards_source_url": REPOSITORY,
            "cards_definition": "yellow_plus_red",
        })
    candidates.sort(key=lambda r: (r["date"], r["home_team"], r["away_team"]))
    dates = [r["date"] for r in candidates]
    return candidates, {
        "candidate_rows": len(candidates),
        "invalid_or_unlabelled_rows": invalid,
        "first_label_date": min(dates) if dates else None,
        "latest_label_date": max(dates) if dates else None,
        "source_id": "open_matchday",
        "source_repository": REPOSITORY,
        "source_commit": DEFAULT_COMMIT,
        "use_restriction": "coverage/provenance audit only; excluded from ML training by source registry",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default=DEFAULT_COMMIT,
                        help="Pinned open-matchday commit SHA; never use an unpinned branch.")
    parser.add_argument("--output", type=Path, default=Path("/tmp/league-one-cards-candidate.csv"))
    parser.add_argument("--metadata", type=Path, default=Path("/tmp/league-one-cards-candidate-metadata.json"))
    args = parser.parse_args()
    if len(args.commit) != 40 or any(c not in "0123456789abcdef" for c in args.commit.lower()):
        raise ValueError("--commit must be a full 40-character Git commit SHA.")
    url = RAW_URL.format(commit=args.commit)
    request = urllib.request.Request(url, headers={"User-Agent": "PredictiveWinning-source-audit/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read()
    digest = hashlib.sha256(payload).hexdigest()
    candidates, metadata = normalize_rows(payload.decode("utf-8-sig"))
    metadata.update({"source_file_url": url, "raw_sha256": digest})
    metadata["source_commit"] = args.commit
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.metadata.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(candidates)
    args.metadata.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
