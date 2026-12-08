#!/usr/bin/env python3
"""Audit League One full-time-goal labels and chronological holdout readiness.

This report is fail-closed. It filters each season to its real competition
window, excludes future/unlabelled fixtures, detects duplicate identities,
and runs the existing 60/20/20 prequential model evaluation without changing
any approval threshold.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import tempfile
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from predictivewinning.historical_model import load_matches, train_evaluate
from scripts.evaluate_goal_model_gates import evaluate as evaluate_goal_gates

COMPETITION_RE = re.compile(r"^English League One (\d{4})/(\d{2})$")
ALLOWED_SOURCES = {"openfootball/england", "openfootball/world", "openfootball/football.json"}
SEASON_END = (5, 31)  # Broad historical window; season-specific final dates override this.
SEASON_END_BY_START_YEAR = {2025: (5, 2)}  # EFL-confirmed 2025/26 regular-season final day.


def _season_window(competition: str):
    match = COMPETITION_RE.fullmatch((competition or "").strip())
    if not match:
        return None
    start_year = int(match.group(1))
    end_suffix = int(match.group(2))
    if end_suffix != (start_year + 1) % 100:
        return None
    return date(start_year, 8, 1), date(start_year + 1, *SEASON_END_BY_START_YEAR.get(start_year, SEASON_END))


def _identity(row):
    norm = lambda value: " ".join((value or "").casefold().split())
    return row["date"], norm(row["home_team"]), norm(row["away_team"])


def audit(input_path: Path, today: date | None = None) -> dict:
    today = today or date.today()
    season_counts = defaultdict(Counter)
    rejected = Counter()
    accepted = {}
    accepted_sources = defaultdict(set)
    with input_path.open(newline="", encoding="utf-8-sig") as stream:
        for number, row in enumerate(csv.DictReader(stream), 2):
            competition = (row.get("competition") or "").strip()
            window = _season_window(competition)
            if window is None:
                continue
            season_counts[competition]["fixture_rows"] += 1
            try:
                match_date = date.fromisoformat((row.get("date") or "").strip()[:10])
            except ValueError:
                rejected["invalid_date"] += 1
                continue
            start, end = window
            if not start <= match_date <= end:
                season_counts[competition]["out_of_season_rows"] += 1
                rejected["out_of_season_row"] += 1
                continue
            if match_date > today:
                rejected["future_fixture"] += 1
                continue
            source_id = (row.get("source_id") or "").strip()
            if source_id not in ALLOWED_SOURCES or row.get("source_license") != "CC0-1.0":
                rejected["unverified_source_or_license"] += 1
                continue
            home, away = (row.get("home_team") or "").strip(), (row.get("away_team") or "").strip()
            if not home or not away or home.casefold() == away.casefold():
                rejected["invalid_team_identity"] += 1
                continue
            hg, ag = (row.get("home_goals") or "").strip(), (row.get("away_goals") or "").strip()
            if not hg or not ag:
                season_counts[competition]["unlabelled_fixtures"] += 1
                rejected["missing_full_time_label"] += 1
                continue
            try:
                hgi, agi = int(hg), int(ag)
                if hgi < 0 or agi < 0:
                    raise ValueError
            except ValueError:
                rejected["invalid_full_time_label"] += 1
                continue
            candidate = {
                "date": match_date.isoformat(), "home_team": home, "away_team": away,
                "home_goals": hgi, "away_goals": agi,
            }
            key = _identity(candidate)
            if key in accepted:
                previous = accepted[key]
                if (previous["home_goals"], previous["away_goals"]) != (hgi, agi):
                    raise ValueError(f"Conflicting full-time labels for fixture {key}")
                accepted_sources[key].add(source_id)
                rejected["duplicate_fixture_row"] += 1
                continue
            accepted[key] = candidate
            accepted_sources[key].add(source_id)
            season_counts[competition]["labelled_unique_fixtures"] += 1
            season_counts[competition]["source:" + source_id] += 1

    rows = sorted(accepted.values(), key=lambda r: (r["date"], r["home_team"], r["away_team"]))
    if len(rows) < 200:
        return {
            "status": "blocked", "reason": "fewer than 200 valid completed League One matches",
            "valid_labelled_matches": len(rows), "seasons": {k: dict(v) for k, v in sorted(season_counts.items())},
            "rejections": dict(sorted(rejected.items())),
        }

    # Run the exact production historical model and its unchanged gate thresholds.
    with tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", suffix=".csv") as temp:
        writer = csv.DictWriter(temp, fieldnames=["date", "home_team", "away_team", "home_goals", "away_goals"])
        writer.writeheader()
        writer.writerows(rows)
        temp.flush()
        model_report = train_evaluate(load_matches(temp.name))

    latest_label_date = max(date.fromisoformat(r["date"]) for r in rows)
    age_days = (today - latest_label_date).days
    gate_report = evaluate_goal_gates(model_report, {"age_days": age_days})

    latest_season = max(
        (name for name in season_counts if _season_window(name)),
        key=lambda name: _season_window(name)[0],
        default=None,
    )
    latest_window = _season_window(latest_season) if latest_season else None
    latest_season_rows = season_counts.get(latest_season, Counter()) if latest_season else Counter()
    latest_season_labels = [
        date.fromisoformat(r["date"]) for r in rows
        if latest_season and _season_window(latest_season)[0] <= date.fromisoformat(r["date"]) <= _season_window(latest_season)[1]
    ]
    latest_season_label_date = max(latest_season_labels, default=None)
    season_complete = bool(
        latest_window and latest_season_label_date and
        latest_season_label_date >= latest_window[1] and
        latest_season_rows.get("fixture_rows", 0) >= 552 and
        latest_season_rows.get("labelled_unique_fixtures", 0) >= 552
    )
    # The model gates can pass on a historical split, but the competition feed
    # remains blocked if the most recent season is materially incomplete.
    overall_pass = gate_report["status"] == "approved" and season_complete
    return {
        "status": "approved" if overall_pass else "blocked",
        "model_gate_status": gate_report["status"],
        "approved_markets": gate_report["approved_markets"],
        "competition": "ENG_3_league-one",
        "market_scope": "full_time_goals_only",
        "valid_labelled_matches": len(rows),
        "distinct_match_dates": len({r["date"] for r in rows}),
        "latest_label_date": latest_label_date.isoformat(),
        "data_age_days": age_days,
        "chronological_sample": model_report["sample"],
        "market_metrics_and_gates": gate_report["markets"],
        "seasons": {k: dict(v) for k, v in sorted(season_counts.items())},
        "latest_season": latest_season,
        "latest_season_expected_window": {
            "start": latest_window[0].isoformat(), "end": latest_window[1].isoformat()
        } if latest_window else None,
        "latest_season_latest_label_date": latest_season_label_date.isoformat() if latest_season_label_date else None,
        "latest_season_date_evidence_url": "https://www.efl.com/news/2026/march/24/sky-bet-efl-end-of-season-schedule--now-confirmed/" if latest_season == "English League One 2025/26" else None,
        "latest_season_complete": season_complete,
        "latest_season_warning": (
            "Latest season does not contain all 552 expected labelled fixtures through its expected regular-season end; "
            "the feed is incomplete or mislabelled and cannot support a current-season approval."
            if not season_complete else None
        ),
        "rejections": dict(sorted(rejected.items())),
        "source_provenance": "OpenFootball CC0 sources; labels are observed final scores, not inferred statistics.",
        "validation_method": model_report["method"],
        "approval_policy": "Existing minimum 50 test matches, minimum 30 calibration matches, age <=365 days, Brier/log-loss better than training-rate baseline, and ECE <=0.05 remain unchanged. Latest-season completeness is an additional fail-closed data-integrity check.",
        "booking_code_requested": False,
        "wager_placed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = audit(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
