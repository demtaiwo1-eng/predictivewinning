#!/usr/bin/env python3
"""Import permission-attested 2025/26 League One full-time results."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

SOURCE_ID = "seanelvidge/England-football-results"
SOURCE_FILE = "League_Results.csv"
SOURCE_URL = "https://github.com/seanelvidge/England-football-results"
LICENSE = "CC-BY-4.0+maintainer-written-permission"
SEASON = "2025/2026"

def normalize_season(value: str) -> str:
    match = re.fullmatch(r"\s*(\d{4})\s*/\s*(\d{2}|\d{4})\s*", value or "")
    if not match:
        return ""
    start, end = match.groups()
    return start + "/" + (end if len(end) == 4 else start[:2] + end)

DIVISION_PATTERN = re.compile(r"^(?:(?:english|efl)\s+)?league\s*(?:one|1)$", re.I)

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def import_rows(source: Path, *, commit: str, expected_sha256: str,
                permission_reference: str, today: date | None = None):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("A full immutable 40-character source commit SHA is required.")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("A 64-character SHA-256 checksum is required.")
    actual_sha = sha256_file(source)
    if actual_sha != expected_sha256:
        raise ValueError("Source CSV checksum does not match the pinned manifest.")
    if not permission_reference.strip():
        raise ValueError("Record the owner's reference for the written permission.")
    today = today or date.today()
    rows, seen = [], set()
    rejected = {"wrong_season_or_division": 0, "future_or_invalid_date": 0,
                "missing_or_invalid_score": 0, "duplicate": 0, "expunged": 0,
                "invalid_expunged_flag": 0}
    with source.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"Date", "Season", "HomeTeam", "AwayTeam", "hGoal", "aGoal",
                    "Division", "Tier", "Expunged"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError("Missing required columns: " + str(sorted(required - set(reader.fieldnames or []))))
        for row in reader:
            season = normalize_season(row.get("Season", ""))
            division = row.get("Division", "").strip()
            if season != SEASON or not DIVISION_PATTERN.fullmatch(division) or row.get("Tier", "").strip() != "3":
                rejected["wrong_season_or_division"] += 1
                continue
            expunged = row.get("Expunged", "").strip()
            if expunged not in {"0", "1"}:
                rejected["invalid_expunged_flag"] += 1
                continue
            if expunged == "1":
                rejected["expunged"] += 1
                continue
            try:
                match_date = date.fromisoformat(row["Date"].strip())
            except (ValueError, TypeError, KeyError):
                rejected["future_or_invalid_date"] += 1
                continue
            if match_date > today:
                rejected["future_or_invalid_date"] += 1
                continue
            try:
                hg, ag = int(row["hGoal"]), int(row["aGoal"])
                if hg < 0 or ag < 0:
                    raise ValueError
            except (ValueError, TypeError, KeyError):
                rejected["missing_or_invalid_score"] += 1
                continue
            home, away = row.get("HomeTeam", "").strip(), row.get("AwayTeam", "").strip()
            if not home or not away or home.casefold() == away.casefold():
                rejected["missing_or_invalid_score"] += 1
                continue
            key = (match_date.isoformat(), " ".join(home.casefold().split()),
                   " ".join(away.casefold().split()))
            if key in seen:
                rejected["duplicate"] += 1
                continue
            seen.add(key)
            rows.append({
                "date": match_date.isoformat(),
                "competition": "English League One 2025/26",
                "home_team": home, "away_team": away, "home_goals": hg, "away_goals": ag,
                "source_id": SOURCE_ID, "source_url": SOURCE_URL,
                "source_license": LICENSE, "source_file": SOURCE_FILE,
                "source_match_id": "|".join(key), "source_commit_sha": commit,
                "source_archive_sha256": actual_sha,
                "permission_reference": permission_reference, "source_expunged": "0",
            })
    rows.sort(key=lambda item: (item["date"], item["home_team"], item["away_team"]))
    return rows, rejected

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--permission-reference", required=True,
        help="Owner's reference to received written permission; do not paste private correspondence.")
    parser.add_argument("--minimum-rows", type=int, default=1)
    args = parser.parse_args()
    rows, rejected = import_rows(args.input, commit=args.commit,
        expected_sha256=args.sha256, permission_reference=args.permission_reference)
    if len(rows) < args.minimum_rows:
        raise SystemExit("FAIL-CLOSED: imported " + str(len(rows)) +
                         " eligible fixtures; minimum is " + str(args.minimum_rows) +
                         "; rejections=" + json.dumps(rejected))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else [
        "date", "competition", "home_team", "away_team", "home_goals", "away_goals",
        "source_id", "source_url", "source_license", "source_file", "source_match_id",
        "source_commit_sha", "source_archive_sha256", "permission_reference", "source_expunged",
    ]
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({
        "rows": len(rows), "rejected": rejected, "source_commit": args.commit,
        "source_sha256": sha256_file(args.input),
        "permission_reference": args.permission_reference,
        "attribution": "English Football League Data, compiled and maintained by Sean Elvidge. Source: https://github.com/seanelvidge/England-football-results. Licence: CC BY 4.0; additional written permission confirmed by application owner."
    }, indent=2))

if __name__ == "__main__":
    main()
