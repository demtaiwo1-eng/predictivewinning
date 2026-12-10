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

from predictivewinning.historical_model import HistoricalTeamModel, MARKETS, _metrics, load_matches
from scripts.evaluate_goal_model_gates import evaluate as evaluate_goal_gates

COMPETITION_RE = re.compile(r"^English League One (\d{4})/(\d{2})$")
ALLOWED_SOURCES = {"openfootball/england", "openfootball/world", "openfootball/football.json", "seanelvidge/England-football-results"}
ALLOWED_LICENSES = {"CC0-1.0", "CC-BY-4.0+maintainer-written-permission"}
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


def _outcome(row, market):
    total = row["home_goals"] + row["away_goals"]
    if market == "over_1_5":
        return int(total >= 2)
    if market == "over_2_5":
        return int(total >= 3)
    if market == "over_3_5":
        return int(total >= 4)
    return int(row["home_goals"] > 0 and row["away_goals"] > 0)


def _strict_frozen_holdout(rows):
    """Fit only on train/calibration; never update or recalibrate on final test."""
    rows = sorted(rows, key=lambda row: row["date"])
    days = sorted({row["date"].date() for row in rows})
    if len(days) < 30:
        raise ValueError("At least 30 distinct match dates are required for a chronological holdout.")
    train_end = days[int(len(days) * 0.60)]
    test_start = days[int(len(days) * 0.80)]
    train_rows = [row for row in rows if row["date"].date() < train_end]
    calibration_rows = [row for row in rows if train_end <= row["date"].date() < test_start]
    test_rows = [row for row in rows if row["date"].date() >= test_start]
    if len(calibration_rows) < 30 or len(test_rows) < 50:
        raise ValueError("Need at least 30 calibration and 50 untouched test matches.")

    model = HistoricalTeamModel()
    for row in train_rows:
        model.update(row)

    # Calibration predictions are generated before revealing any result from
    # the same date. Calibration results may update the model before final test.
    calibration_predictions = []
    by_day = defaultdict(list)
    for row in calibration_rows:
        by_day[row["date"].date()].append(row)
    for match_day in sorted(by_day):
        day_rows = by_day[match_day]
        calibration_predictions.extend(
            model.predict(row["home_team"], row["away_team"])["raw_probabilities"]
            for row in day_rows
        )
        for row in day_rows:
            model.update(row)
    model.fit_calibration(calibration_predictions, calibration_rows)

    # Frozen final test: all test predictions use the same post-calibration
    # model state. No test result is ever fed back into the model.
    test_predictions = [
        model.predict(row["home_team"], row["away_team"])["raw_probabilities"]
        for row in test_rows
    ]
    metrics = {}
    for market in MARKETS:
        calibration_ps = [prediction[market] for prediction in calibration_predictions]
        calibration_ys = [_outcome(row, market) for row in calibration_rows]
        test_raw = [prediction[market] for prediction in test_predictions]
        test_calibrated = [model.calibrators[market].predict(p) for p in test_raw]
        test_ys = [_outcome(row, market) for row in test_rows]
        training_rate = sum(_outcome(row, market) for row in train_rows) / len(train_rows)
        metrics[market] = {
            "raw": _metrics(test_raw, test_ys),
            "calibrated": _metrics(test_calibrated, test_ys),
            "training_rate_baseline": _metrics([training_rate] * len(test_ys), test_ys),
            "calibration_matches": len(calibration_ps),
            "calibration_positive_count": sum(calibration_ys),
            "training_rate": training_rate,
        }
    return {
        "sample": {
            "total": len(rows), "train": len(train_rows),
            "calibration": len(calibration_rows), "test": len(test_rows),
            "train_end_date_exclusive": train_end.isoformat(),
            "calibration_end_date_exclusive": test_start.isoformat(),
            "first_date": rows[0]["date"].isoformat(),
            "last_date": rows[-1]["date"].isoformat(),
        },
        "metrics": metrics,
        "method": "strict chronological 60/20/20; pre-match same-day batching; calibration fitted only on middle split; model frozen before final test; no final-test outcomes used for updates or calibration",
    }


def audit(input_path: Path, today: date | None = None) -> dict:
    today = today or date.today()
    season_counts = defaultdict(Counter)
    season_fixture_identities = defaultdict(set)
    season_source_fixture_pairs = defaultdict(lambda: defaultdict(set))
    season_source_fixture_rows = defaultdict(Counter)
    rejected = Counter()
    accepted = {}
    accepted_sources = defaultdict(set)
    accepted_competitions = {}
    quarantined_conflicts = {}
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
            if source_id not in ALLOWED_SOURCES or row.get("source_license") not in ALLOWED_LICENSES:
                rejected["unverified_source_or_license"] += 1
                continue
            if source_id == "seanelvidge/England-football-results" and not all(
                row.get(field, "").strip() for field in (
                    "source_file", "source_match_id", "source_commit_sha",
                    "source_archive_sha256", "permission_reference"
                )
            ):
                rejected["unverified_source_or_license"] += 1
                continue
            home, away = (row.get("home_team") or "").strip(), (row.get("away_team") or "").strip()
            if not home or not away or home.casefold() == away.casefold():
                rejected["invalid_team_identity"] += 1
                continue
            normalized_home = " ".join(home.casefold().split())
            normalized_away = " ".join(away.casefold().split())
            season_fixture_identities[competition].add((match_date.isoformat(), normalized_home, normalized_away))
            season_source_fixture_pairs[competition][source_id].add((normalized_home, normalized_away))
            season_source_fixture_rows[competition][source_id] += 1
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
            if key in quarantined_conflicts:
                quarantined_conflicts[key]["source_ids"].append(source_id)
                rejected["conflicting_fixture_quarantined"] += 1
                continue
            if key in accepted:
                previous = accepted[key]
                if (previous["home_goals"], previous["away_goals"]) != (hgi, agi):
                    prior_sources = sorted(accepted_sources[key])
                    quarantined_conflicts[key] = {
                        "date": key[0], "home_team": home, "away_team": away,
                        "labels": [
                            {"home_goals": previous["home_goals"], "away_goals": previous["away_goals"], "source_ids": prior_sources},
                            {"home_goals": hgi, "away_goals": agi, "source_ids": [source_id]},
                        ],
                        "source_ids": prior_sources + [source_id],
                        "resolution": "quarantined; neither score used for training until independently reconciled",
                    }
                    del accepted[key]
                    for prior_source in accepted_sources[key]:
                        season_counts[accepted_competitions[key]]["source:" + prior_source] -= 1
                    season_counts[accepted_competitions[key]]["labelled_unique_fixtures"] -= 1
                    accepted_sources.pop(key, None)
                    accepted_competitions.pop(key, None)
                    rejected["conflicting_fixture_quarantined"] += 1
                    continue
                accepted_sources[key].add(source_id)
                rejected["duplicate_fixture_row"] += 1
                continue
            accepted[key] = candidate
            accepted_sources[key].add(source_id)
            accepted_competitions[key] = competition
            season_counts[competition]["labelled_unique_fixtures"] += 1
            season_counts[competition]["source:" + source_id] += 1

    rows = sorted(accepted.values(), key=lambda r: (r["date"], r["home_team"], r["away_team"]))
    if len(rows) < 200:
        return {
            "status": "blocked", "reason": "fewer than 200 valid completed League One matches",
            "valid_labelled_matches": len(rows), "seasons": {k: dict(v) for k, v in sorted(season_counts.items())},
            "rejections": dict(sorted(rejected.items())),
            "quarantined_conflicts": list(quarantined_conflicts.values()),
        }

    # Run the exact production historical model and its unchanged gate thresholds.
    with tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", suffix=".csv") as temp:
        writer = csv.DictWriter(temp, fieldnames=["date", "home_team", "away_team", "home_goals", "away_goals"])
        writer.writeheader()
        writer.writerows(rows)
        temp.flush()
        model_rows = load_matches(temp.name)
    model_report = _strict_frozen_holdout(model_rows)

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
    latest_in_window_fixture_rows = (
        latest_season_rows.get("fixture_rows", 0) -
        latest_season_rows.get("out_of_season_rows", 0)
    )
    latest_cross_source_fixture_identity_count = len(season_fixture_identities.get(latest_season, set()))
    latest_source_pair_counts = {
        source: len(pairs)
        for source, pairs in sorted(season_source_fixture_pairs.get(latest_season, {}).items())
    }
    latest_source_row_counts = dict(sorted(season_source_fixture_rows.get(latest_season, {}).items()))
    # The permission-attested results source is a single-source count, not a
    # claim of independent schedule verification. Prefer it over the union of
    # partially overlapping feeds, which can inflate one season above 552.
    permission_source_pairs = latest_source_pair_counts.get("seanelvidge/England-football-results")
    latest_fixture_identity_count = (
        permission_source_pairs if permission_source_pairs is not None
        else latest_cross_source_fixture_identity_count
    )
    latest_labelled_fixtures = latest_season_rows.get("labelled_unique_fixtures", 0)
    schedule_reconciliation_status = "blocked_no_independent_authoritative_fixture_schedule"
    season_complete = bool(
        latest_window and latest_season_label_date and
        latest_season_label_date >= latest_window[1] and
        latest_fixture_identity_count == 552 and latest_labelled_fixtures == 552 and
        not quarantined_conflicts and schedule_reconciliation_status == "verified"
    )
    latest_in_window_fixtures = latest_fixture_identity_count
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
        "latest_season_expected_fixtures": 552 if latest_season else None,
        "latest_season_in_window_fixture_rows": latest_in_window_fixture_rows,
        "latest_season_in_window_fixtures": latest_in_window_fixtures,
        "latest_season_fixture_identity_count": latest_fixture_identity_count,
        "latest_season_cross_source_fixture_identity_count": latest_cross_source_fixture_identity_count,
        "latest_season_source_fixture_pair_counts": latest_source_pair_counts,
        "latest_season_source_fixture_row_counts": latest_source_row_counts,
        "latest_season_fixture_identity_count_basis": (
            "permission_attested_source_home_away_pairs; not independently reconciled to EFL schedule"
            if permission_source_pairs is not None else "cross_source_date_home_away_union; not independently reconciled to EFL schedule"
        ),
        "latest_season_labelled_fixtures": latest_labelled_fixtures,
        "schedule_reconciliation_status": schedule_reconciliation_status,
        "latest_season_fixture_coverage_ratio": round(latest_fixture_identity_count / 552, 4) if latest_season else None,
        "latest_season_label_coverage_ratio": round(latest_labelled_fixtures / 552, 4) if latest_season else None,
        "latest_season_unlabelled_in_window": latest_season_rows.get("unlabelled_fixtures", 0),
        "latest_season_date_evidence_url": "https://www.efl.com/news/2026/march/24/sky-bet-efl-end-of-season-schedule--now-confirmed/" if latest_season == "English League One 2025/26" else None,
        "latest_season_complete": season_complete,
        "latest_season_warning": (
            "Latest season does not contain all 552 expected in-window fixtures with full-time labels through its expected regular-season end; "
            "the feed is incomplete or mislabelled and cannot support a current-season approval."
            if not season_complete else None
        ),
        "rejections": dict(sorted(rejected.items())),
        "quarantined_conflicts": list(quarantined_conflicts.values()),
        "source_provenance": "OpenFootball CC0 sources and owner-attested, permission-backed England-football-results rows; labels are observed full-time scores, not inferred statistics.",
        "validation_method": model_report["method"],
        "final_test_is_frozen": True,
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
