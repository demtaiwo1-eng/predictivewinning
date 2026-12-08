#!/usr/bin/env python3
"""Audit recent La Liga card-label candidates without admitting unlicensed data.

The open-matchday CSV exposes a row-level winning-provider field, not a
field-level source for yellow/red card statistics. Its disclaimer also leaves
upstream provider terms in force. This script therefore counts complete
candidate labels for acquisition planning but never writes training rows or
marks the candidates eligible.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

COMPETITION_DIR = "ESP_1_la-liga"
CARD_FIELDS = ("home_yellow", "away_yellow", "home_red", "away_red")
MIN_TEST = 50
MIN_CALIBRATION = 30
TRAINING_FIELDS = ["date", "competition", "home_team", "away_team", "home_corners", "away_corners", "home_cards", "away_cards", "half_time_home_goals", "half_time_away_goals", "first5_goal", "cards_source_id", "cards_source_url", "cards_definition"]


def load_source_registry(path: Path) -> dict:
    registry = json.loads(path.read_text(encoding="utf-8"))
    if registry.get("competition") != "ESP_1_la-liga" or registry.get("market") != "cards_over_2_5":
        raise ValueError("La Liga cards source registry has the wrong competition or market scope.")
    if registry.get("registry_version") != 1 or not isinstance(registry.get("sources"), list):
        raise ValueError("La Liga cards source registry version or source list is invalid.")
    return registry


def _count(value: str) -> bool:
    try:
        n = float(value)
        return math.isfinite(n) and n >= 0 and n.is_integer()
    except (TypeError, ValueError):
        return False


def _split(rows: list[dict]) -> dict:
    dates = sorted({r["date"] for r in rows})
    if len(dates) < 30:
        return {
            "train_matches": 0, "candidate_calibration_matches": 0,
            "candidate_test_matches": 0, "effective_calibration_matches": 0,
            "effective_test_matches": 0, "train_end_exclusive": None,
            "calibration_end_exclusive": None, "test_start": None,
            "calibration_positive": 0, "calibration_negative": 0,
        }
    train_end = dates[int(0.60 * len(dates))]
    test_start = dates[int(0.80 * len(dates))]
    train = [r for r in rows if r["date"] < train_end]
    calibration = [r for r in rows if train_end <= r["date"] < test_start]
    test = [r for r in rows if r["date"] >= test_start]

    # Match the production model's 100-labelled-match availability floor and
    # same-day batch prediction: no row from a date is predicted using another
    # result from that same date.
    history = len(train)
    by_calibration_day: dict[str, list[dict]] = {}
    for row in calibration:
        by_calibration_day.setdefault(row["date"], []).append(row)
    effective_calibration = 0
    for match_day in sorted(by_calibration_day):
        day_rows = by_calibration_day[match_day]
        if history >= 100:
            effective_calibration += len(day_rows)
        history += len(day_rows)
    effective_test = len(test) if history >= 100 else 0
    positive = sum(
        int(int(r["home_cards"]) + int(r["away_cards"]) >= 3)
        for r in calibration if r.get("home_cards") is not None and r.get("away_cards") is not None
    )
    negative = len(calibration) - positive
    return {
        "train_matches": len(train),
        "candidate_calibration_matches": len(calibration),
        "candidate_test_matches": len(test),
        "effective_calibration_matches": effective_calibration,
        "effective_test_matches": effective_test,
        "train_end_exclusive": train_end,
        "calibration_end_exclusive": test_start,
        "test_start": test_start,
        "calibration_positive": positive,
        "calibration_negative": negative,
    }

def audit_archive(archive_path: Path, as_of: date | None = None, source_commit: str | None = None, registry_path: Path | None = None, training_output: Path | None = None) -> dict:
    as_of = as_of or datetime.now(timezone.utc).date()
    if source_commit is not None and not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("source_commit must be a full 40-character Git commit SHA.")
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    registry_path = registry_path or Path("docs/la-liga-cards-source-registry.json")
    registry = load_source_registry(registry_path)
    registry_digest = hashlib.sha256(registry_path.read_bytes()).hexdigest()
    by_season: dict[str, list[dict]] = {}
    with zipfile.ZipFile(archive_path) as archive:
        names = sorted(
            n for n in archive.namelist()
            if re.search(r"/data/ESP_1_la-liga/results_\d{4}\.csv$", n)
        )
        for name in names:
            season = Path(name).stem.removeprefix("results_")
            rows = []
            with archive.open(name) as raw:
                reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
                required = {"date", "home", "away", "source", *CARD_FIELDS}
                missing = required - set(reader.fieldnames or [])
                if missing:
                    raise ValueError(f"{name} missing columns: {', '.join(sorted(missing))}")
                for number, row in enumerate(reader, 2):
                    match_date = str(row.get("date") or "").strip()
                    try:
                        parsed = date.fromisoformat(match_date)
                    except ValueError:
                        continue
                    if parsed > as_of:
                        continue
                    if not str(row.get("home") or "").strip() or not str(row.get("away") or "").strip():
                        continue
                    if not all(_count(row.get(field, "")) for field in CARD_FIELDS):
                        continue
                    rows.append({
                        "date": parsed.isoformat(),
                        "home": row["home"].strip(),
                        "away": row["away"].strip(),
                        "home_cards": int(row["home_yellow"]) + int(row["home_red"]),
                        "away_cards": int(row["away_yellow"]) + int(row["away_red"]),
                        "row_provider": str(row.get("source") or "").strip() or "unknown",
                        "csv_row": number,
                    })
            by_season[season] = rows

    seasons = {}
    admitted_training_rows = []
    for season, rows in sorted(by_season.items()):
        seen = set()
        unique = []
        duplicate_count = 0
        for row in rows:
            key = (row["date"], " ".join(row["home"].casefold().split()),
                   " ".join(row["away"].casefold().split()))
            if key in seen:
                duplicate_count += 1
                continue
            seen.add(key)
            unique.append(row)
        split = _split(unique)
        provider_counts = Counter(r["row_provider"] for r in unique)
        season_admitted = []
        for row in unique:
            mapping = registry.get("row_provider_mappings", {}).get(row["row_provider"], {})
            source_id = mapping.get("cards_source_id")
            source = next((s for s in registry["sources"] if s.get("source_id") == source_id), None)
            permission_verified = bool(
                mapping.get("field_level_source_verified") is True
                and str(mapping.get("evidence_url") or "").strip()
                and source
                and source.get("rights_status") == "verified_written_permission"
                and source.get("machine_learning_training") is True
                and source.get("derived_model_deployment") is True
                and source.get("competition") == "ESP_1_la-liga"
                and source.get("market") == "cards_over_2_5"
                and source.get("card_definition") == "yellow_plus_red"
                and str(source.get("permission_evidence_url") or "").strip()
                and str(source.get("source_url") or "").strip()
                and str(source.get("license") or "").strip()
            )
            if permission_verified:
                season_admitted.append({
                    "date": row["date"], "competition": "ESP_1_la-liga",
                    "home_team": row["home"], "away_team": row["away"],
                    "home_corners": "", "away_corners": "",
                    "home_cards": row["home_cards"], "away_cards": row["away_cards"],
                    "half_time_home_goals": "", "half_time_away_goals": "",
                    "first5_goal": "", "cards_source_id": source_id,
                    "cards_source_url": source["source_url"],
                    "cards_definition": "yellow_plus_red",
                })
        admitted_training_rows.extend(season_admitted)
        seasons[season] = {
            "complete_card_candidate_matches": len(unique),
            "admitted_training_matches": len(season_admitted),
            "duplicate_rows": duplicate_count,
            "row_provider_counts": dict(sorted(provider_counts.items())),
            **split,
            "test_sample_gap": max(0, MIN_TEST - split["effective_test_matches"]),
            "calibration_sample_gap": max(0, MIN_CALIBRATION - split["effective_calibration_matches"]),
            "required_test_matches": MIN_TEST,
            "required_calibration_matches": MIN_CALIBRATION,
            "admission_status": "admitted_from_verified_source" if season_admitted else "blocked_unverified_field_level_source_and_upstream_rights",
        }

    if training_output is not None:
        training_output.parent.mkdir(parents=True, exist_ok=True)
        with training_output.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=TRAINING_FIELDS)
            writer.writeheader()
            writer.writerows(admitted_training_rows)
    total_candidates = sum(v["complete_card_candidate_matches"] for v in seasons.values())
    total_test = sum(v["candidate_test_matches"] for v in seasons.values())
    total_cal = sum(v["candidate_calibration_matches"] for v in seasons.values())
    return {
        "report_version": 1,
        "competition": "La Liga",
        "competition_directory": COMPETITION_DIR,
        "market": "cards_over_2_5",
        "card_definition_candidate": "yellow_plus_red",
        "source_repository": "https://github.com/oladeeayo/open-matchday",
        "source_disclaimer": "https://github.com/oladeeayo/open-matchday/blob/master/DISCLAIMER.md",
        "archive_sha256": digest,
        "source_commit_sha": source_commit,
        "source_registry": str(registry_path),
        "source_registry_sha256": registry_digest,
        "open_matchday_rights_status": next((s.get("rights_status") for s in registry["sources"] if s.get("source_id") == "open_matchday_compilation"), "not_registered"),
        "as_of_date_utc": as_of.isoformat(),
        "seasons": seasons,
        "complete_card_candidate_matches": total_candidates,
        "candidate_test_matches_sum_not_a_combined_holdout": total_test,
        "candidate_calibration_matches_sum_not_a_combined_calibration": total_cal,
        "admitted_training_matches": len(admitted_training_rows),
        "admission_status": "admitted_from_verified_source" if admitted_training_rows else "blocked_unverified_field_level_source_and_upstream_rights",
        "training_output": str(training_output) if training_output is not None else None,
        "blocking_reasons": [] if admitted_training_rows else [
            "The source column identifies the winning provider for the whole match row, not the exact provider of the card fields.",
            "The dataset disclaimer says underlying provider terms remain applicable.",
            "No verified source-specific permission for La Liga card ML training and derived-model deployment is attached to each card label.",
            "Yellow/red counting and second-yellow treatment must be reconciled with the target market settlement definition.",
        ],
        "model_gates_changed": False,
        "note": "Candidate counts are acquisition diagnostics only. This report does not admit labels to model training and does not establish that a market is validated.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--as-of-date", type=date.fromisoformat)
    parser.add_argument("--source-commit", help="Immutable 40-character upstream commit SHA")
    parser.add_argument("--registry", type=Path, default=Path("docs/la-liga-cards-source-registry.json"))
    parser.add_argument("--training-output", type=Path, help="CSV of labels admitted only by verified source permissions")
    args = parser.parse_args()
    report = audit_archive(args.archive, args.as_of_date, args.source_commit, args.registry, args.training_output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
