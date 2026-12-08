#!/usr/bin/env python3
"""Reconcile League One result labels against a captured official EFL fixture/result schedule.

The input schedule must be a row-level export from EFL Match Centre (or an
EFL-published fixture calendar), not a third-party reconstruction. This tool
never guesses which conflicting score is correct: an EFL score can resolve a
source conflict, while missing official scores, unmatched fixtures, duplicate
official IDs, and unresolved date/score discrepancies keep the report blocked.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

SEASON = "English League One 2025/26"
START = date(2025, 8, 1)
END = date(2026, 5, 2)
EXPECTED_REGULAR_FIXTURES = 552
ALLOWED_SOURCES = {"openfootball/england", "openfootball/world", "openfootball/football.json", "seanelvidge/England-football-results"}
ALLOWED_LICENSES = {"CC0-1.0", "CC-BY-4.0+maintainer-written-permission"}
REQUIRED_SCHEDULE_COLUMNS = {
    "official_fixture_id", "date", "phase", "home_team", "away_team",
    "status", "home_goals", "away_goals", "source_url",
}
REQUIRED_RESULT_COLUMNS = {
    "date", "competition", "home_team", "away_team", "home_goals",
    "away_goals", "source_id", "source_license",
}


def norm_team(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().casefold()
    value = re.sub(r"\b(fc|afc)\b", " ", value)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


def fixture_key(row: dict[str, str]) -> tuple[str, str]:
    return norm_team(row["home_team"]), norm_team(row["away_team"])


def _read_csv(path: Path, required: set[str]) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} missing columns: {', '.join(sorted(missing))}")
        return list(reader)


def _score(row: dict[str, str]) -> tuple[int, int] | None:
    home, away = (row.get("home_goals") or "").strip(), (row.get("away_goals") or "").strip()
    if not home or not away:
        return None
    try:
        h, a = int(home), int(away)
    except ValueError:
        return None
    return (h, a) if h >= 0 and a >= 0 else None


def reconcile(schedule_path: Path, results_path: Path) -> dict:
    schedule = _read_csv(schedule_path, REQUIRED_SCHEDULE_COLUMNS)
    results = _read_csv(results_path, REQUIRED_RESULT_COLUMNS)
    schedule_ids: set[str] = set()
    official_by_pair: dict[tuple[str, str], dict] = {}
    official_rows = []
    errors: list[str] = []
    for line, row in enumerate(schedule, 2):
        if (row.get("phase") or "").strip().casefold() != "regular_season":
            continue
        source_url = (row.get("source_url") or "").strip()
        host = (urlparse(source_url).hostname or "").lower()
        if host not in {"efl.com", "www.efl.com"}:
            errors.append(f"schedule line {line}: source_url is not an EFL URL")
        fixture_id = (row.get("official_fixture_id") or "").strip()
        if not fixture_id or fixture_id in schedule_ids:
            errors.append(f"schedule line {line}: missing or duplicate official_fixture_id")
        schedule_ids.add(fixture_id)
        try:
            match_date = date.fromisoformat((row.get("date") or "")[:10])
        except ValueError:
            errors.append(f"schedule line {line}: invalid fixture date")
            continue
        if not START <= match_date <= END:
            errors.append(f"schedule line {line}: regular-season fixture date outside official season window")
        key = fixture_key(row)
        if not all(key) or key in official_by_pair:
            errors.append(f"schedule line {line}: missing or duplicate home/away pairing")
            continue
        status = (row.get("status") or "").strip().casefold().replace(" ", "_")
        if status not in {"finished", "full_time", "ft", "completed"}:
            errors.append(f"schedule line {line}: official fixture is not marked finished")
        official = dict(row)
        official["parsed_date"] = match_date
        official["score"] = _score(row)
        official_by_pair[key] = official
        official_rows.append(official)

    clubs = {team for row in official_rows for team in fixture_key(row)}
    home_counts = defaultdict(int)
    away_counts = defaultdict(int)
    for row in official_rows:
        home, away = fixture_key(row)
        home_counts[home] += 1
        away_counts[away] += 1
    structure_valid = (
        len(official_rows) == EXPECTED_REGULAR_FIXTURES
        and len(clubs) == 24
        and all(home_counts[c] == 23 and away_counts[c] == 23 for c in clubs)
    )
    if not structure_valid:
        errors.append("official schedule must contain 552 unique regular-season fixtures, 24 clubs, and 23 home/23 away fixtures per club")

    source_by_pair: dict[tuple[str, str], list[dict]] = defaultdict(list)
    ignored_rows = 0
    for row in results:
        if (row.get("competition") or "").strip() != SEASON:
            continue
        try:
            row_date = date.fromisoformat((row.get("date") or "")[:10])
        except ValueError:
            ignored_rows += 1
            continue
        if not START <= row_date <= END:
            ignored_rows += 1
            continue
        key = fixture_key(row)
        source_id = (row.get("source_id") or "").strip()
        license_id = (row.get("source_license") or "").strip()
        if source_id not in ALLOWED_SOURCES or license_id not in ALLOWED_LICENSES:
            continue
        if source_id == "seanelvidge/England-football-results" and not all(
            (row.get(field) or "").strip() for field in (
                "source_file", "source_match_id", "source_commit_sha",
                "source_archive_sha256", "permission_reference"
            )
        ):
            continue
        if key in official_by_pair:
            item = dict(row)
            item["parsed_date"] = row_date
            item["score"] = _score(row)
            source_by_pair[key].append(item)

    reconciled = []
    unresolved = []
    date_mismatches = []
    score_conflicts = []
    missing_official_scores = []
    for key, official in official_by_pair.items():
        candidates = source_by_pair.get(key, [])
        official_score = official["score"]
        valid_labels = [r for r in candidates if r["score"] is not None]
        label_scores = sorted({r["score"] for r in valid_labels})
        date_matches = [r for r in candidates if r["parsed_date"] == official["parsed_date"]]
        if not candidates:
            unresolved.append({"fixture_id": official["official_fixture_id"], "reason": "no source result row"})
            continue
        if official_score is None:
            missing_official_scores.append(official["official_fixture_id"])
            unresolved.append({"fixture_id": official["official_fixture_id"], "reason": "official EFL result score missing"})
            continue
        if not date_matches:
            date_mismatches.append({
                "fixture_id": official["official_fixture_id"],
                "official_date": official["parsed_date"].isoformat(),
                "source_dates": sorted({r["parsed_date"].isoformat() for r in candidates}),
            })
        if any(score != official_score for score in label_scores):
            score_conflicts.append({
                "fixture_id": official["official_fixture_id"],
                "home_team": official["home_team"], "away_team": official["away_team"],
                "official_score": list(official_score),
                "source_scores": [
                    {"score": list(score), "sources": sorted({r["source_id"] for r in valid_labels if r["score"] == score})}
                    for score in label_scores
                ],
                "resolution": "official EFL score selected; conflicting source labels excluded",
            })
        if official_score not in label_scores:
            unresolved.append({"fixture_id": official["official_fixture_id"], "reason": "no licensed source score agrees with official EFL result"})
            continue
        if not any(r["parsed_date"] == official["parsed_date"] and r["score"] == official_score for r in valid_labels):
            unresolved.append({"fixture_id": official["official_fixture_id"], "reason": "no licensed source row matches both official EFL date and score"})
            continue
        reconciled.append({
            "official_fixture_id": official["official_fixture_id"],
            "date": official["parsed_date"].isoformat(),
            "home_team": official["home_team"], "away_team": official["away_team"],
            "home_goals": official_score[0], "away_goals": official_score[1],
            "source_ids": sorted({r["source_id"] for r in valid_labels if r["parsed_date"] == official["parsed_date"] and r["score"] == official_score}),
        })

    passed = (
        structure_valid and not errors and not unresolved
        and len(reconciled) == EXPECTED_REGULAR_FIXTURES
        and len({r["official_fixture_id"] for r in reconciled}) == EXPECTED_REGULAR_FIXTURES
    )
    return {
        "status": "verified" if passed else "blocked",
        "competition": "ENG_3_league-one",
        "season": "2025/26",
        "official_schedule_source": "EFL Match Centre / EFL-published fixture calendar",
        "official_regular_season_expected": EXPECTED_REGULAR_FIXTURES,
        "official_schedule_rows": len(official_rows),
        "official_club_count": len(clubs),
        "reconciled_fixture_count": len(reconciled),
        "unresolved_fixture_count": len(unresolved),
        "date_mismatch_count": len(date_mismatches),
        "source_score_conflict_count": len(score_conflicts),
        "missing_official_score_count": len(missing_official_scores),
        "ignored_out_of_window_or_invalid_result_rows": ignored_rows,
        "errors": errors,
        "unresolved": unresolved,
        "date_mismatches": date_mismatches,
        "source_score_conflicts": score_conflicts,
        "reconciled_fixtures": reconciled,
        "approval_note": "This report only verifies fixture identities and score labels. It does not approve any prediction market or booking.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--official-schedule", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = reconcile(args.official_schedule, args.results)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "reconciled_fixtures"}, indent=2))
    if report["status"] != "verified":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
