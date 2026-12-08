#!/usr/bin/env python3
"""Audit League One cards rows against source-specific ML permissions.

The script fails closed: no row is admitted unless its own source identifier
has documented permission for machine-learning training on this exact market
and competition. It never derives card labels from unrelated statistics.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

COMPETITION = "ENG_3_league-one"
MARKET = "cards"
CARD_DEFINITION = "yellow_plus_red"
FIELDS = [
    "date", "competition", "home_team", "away_team",
    "home_cards", "away_cards", "cards_source_id",
    "cards_source_url", "cards_definition",
]


def parse_date(value: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        for fmt in ("%d/%m/%Y", "%d/%m/%y"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                return None


def valid_count(value: Any) -> bool:
    try:
        number = float(value)
        return math.isfinite(number) and number >= 0 and number.is_integer()
    except (TypeError, ValueError):
        return False


def load_registry(path: Path) -> dict[str, dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("competition_id") != COMPETITION or raw.get("market") != MARKET:
        raise ValueError("Source registry must be scoped to ENG_3_league-one cards.")
    sources = {}
    for item in raw.get("sources", []):
        source_id = str(item.get("source_id", "")).strip()
        if not source_id or source_id in sources:
            raise ValueError("Registry source_id values must be non-empty and unique.")
        sources[source_id] = item
    return sources


def source_is_eligible(source_id: str, row: dict, registry: dict[str, dict]) -> tuple[bool, str]:
    source = registry.get(source_id)
    if source is None:
        return False, "source_id_not_registered"
    # Project-wide zero-cost policy: free access must cover the required scope.
    access_cost = source.get("access_cost_usd")
    if isinstance(access_cost, bool) or not isinstance(access_cost, (int, float)) or not math.isfinite(access_cost) or access_cost != 0:
        return False, "source_cost_not_verified_zero"
    if source.get("subscription_required") is not False:
        return False, "source_requires_subscription_or_unverified"
    if source.get("payment_card_required") is not False:
        return False, "source_requires_payment_card_or_unverified"
    if source.get("paid_upgrade_required_for_scope") is not False:
        return False, "source_scope_requires_paid_upgrade_or_unverified"
    if source.get("machine_learning_training") is not True:
        return False, "source_does_not_permit_ml_training"
    if COMPETITION not in source.get("competition_coverage", []):
        return False, "source_does_not_cover_league_one"
    if MARKET not in source.get("market_coverage", []):
        return False, "source_does_not_cover_aggregate_cards"
    if not str(source.get("license", "")).strip() or not str(source.get("license_evidence_url", "")).strip():
        return False, "source_license_evidence_missing"
    admission = source.get("admission_record") or {}
    if admission.get("permission_status") != "verified":
        return False, "permission_not_verified"
    if admission.get("permission_basis") not in {"written_permission", "explicit_compatible_license"}:
        return False, "permission_basis_not_accepted"
    if not str(admission.get("permission_evidence_url") or "").strip():
        return False, "permission_evidence_missing"
    required_scope = {"ENG_3_league-one", "cards", "machine_learning_training", "derived_model_deployment"}
    if not required_scope.issubset(set(admission.get("permission_scope") or [])):
        return False, "permission_scope_incomplete"
    if admission.get("upstream_provenance_verified") is not True or not admission.get("upstream_providers"):
        return False, "upstream_provenance_unverified"
    if admission.get("zero_cost_verified") is not True:
        return False, "zero_cost_not_independently_verified"
    supplied_url = str(row.get("cards_source_url", "")).strip()
    registered_url = str(source.get("source_url", "")).strip()
    if not supplied_url or (registered_url and supplied_url != registered_url):
        return False, "row_source_url_missing_or_mismatched"
    if row.get("cards_definition") != CARD_DEFINITION:
        return False, "card_definition_not_yellow_plus_red"
    return True, "eligible"


def chronological_counts(rows: list[dict]) -> dict:
    dates = sorted({r["_date"] for r in rows})
    if not dates:
        return {"train_matches": 0, "calibration_matches": 0, "test_matches": 0,
                "calibration_cutoff_exclusive": None, "test_cutoff_exclusive": None}
    calibration_index = int(len(dates) * 0.60)
    test_index = int(len(dates) * 0.80)
    calibration_cutoff = dates[calibration_index] if calibration_index < len(dates) else None
    test_cutoff = dates[test_index] if test_index < len(dates) else None
    train = [r for r in rows if r["_date"] < (calibration_cutoff or dates[-1])]
    calibration = [r for r in rows if calibration_cutoff and r["_date"] >= calibration_cutoff
                   and r["_date"] < (test_cutoff or dates[-1])]
    test = [r for r in rows if test_cutoff and r["_date"] >= test_cutoff]
    return {
        "train_matches": len(train),
        "calibration_matches": len(calibration),
        "test_matches": len(test),
        "calibration_cutoff_exclusive": calibration_cutoff.isoformat() if calibration_cutoff else None,
        "test_cutoff_exclusive": test_cutoff.isoformat() if test_cutoff else None,
    }


def audit(input_path: Path, registry_path: Path, today: date | None = None) -> tuple[dict, list[dict]]:
    today = today or date.today()
    registry = load_registry(registry_path)
    eligible_rows: list[dict] = []
    rejection_reasons: Counter = Counter()
    invalid_date = invalid_label = duplicate_rows = wrong_competition = 0
    seen_admitted = set()
    candidate_sources_by_fixture: dict[tuple, set[str]] = {}
    permitted_sources_by_fixture: dict[tuple, set[str]] = {}
    candidate_observations_by_source: Counter = Counter()
    admitted_observations_by_source: Counter = Counter()
    with input_path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = set(FIELDS)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Input CSV missing provenance columns: " + ", ".join(sorted(missing)))
        for row in reader:
            competition = (row.get("competition") or "").strip()
            if competition not in {COMPETITION, "League One", "EFL League One"}:
                wrong_competition += 1
                continue
            match_date = parse_date(row.get("date", ""))
            if match_date is None or match_date > today:
                invalid_date += 1
                rejection_reasons["invalid_or_future_date"] += 1
                continue
            if not all(str(row.get(k, "")).strip() for k in ("home_team", "away_team")):
                rejection_reasons["missing_team_identity"] += 1
                continue
            if not valid_count(row.get("home_cards")) or not valid_count(row.get("away_cards")):
                invalid_label += 1
                rejection_reasons["missing_or_invalid_card_count"] += 1
                continue
            source_id = str(row.get("cards_source_id", "")).strip() or "unknown_source"
            candidate_observations_by_source[source_id] += 1
            key = (match_date.isoformat(), row["home_team"].strip().casefold(),
                   row["away_team"].strip().casefold())
            candidate_sources_by_fixture.setdefault(key, set()).add(source_id)
            permitted, reason = source_is_eligible(source_id, row, registry)
            if not permitted:
                rejection_reasons[reason] += 1
                continue
            permitted_sources_by_fixture.setdefault(key, set()).add(source_id)
            if key in seen_admitted:
                duplicate_rows += 1
                rejection_reasons["duplicate_fixture"] += 1
                continue
            seen_admitted.add(key)
            admitted_observations_by_source[source_id] += 1
            eligible_rows.append({
                "date": match_date.isoformat(),
                "competition": COMPETITION,
                "home_team": row["home_team"].strip(),
                "away_team": row["away_team"].strip(),
                "home_cards": int(float(row["home_cards"])),
                "away_cards": int(float(row["away_cards"])),
                "cards_source_id": source_id,
                "cards_source_url": row["cards_source_url"].strip(),
                "cards_definition": CARD_DEFINITION,
            })
    non_overlapping_candidate_observations_by_source: Counter = Counter()
    for fixture_key, source_ids in candidate_sources_by_fixture.items():
        admitted_sources = permitted_sources_by_fixture.get(fixture_key) or set()
        attribution_source = sorted(admitted_sources or source_ids)[0]
        non_overlapping_candidate_observations_by_source[attribution_source] += 1
    eligible_rows.sort(key=lambda r: (r["date"], r["home_team"], r["away_team"]))
    for row in eligible_rows:
        row["_date"] = date.fromisoformat(row["date"])
    split = chronological_counts(eligible_rows)
    latest = max((r["_date"] for r in eligible_rows), default=None)
    age = (today - latest).days if latest else None
    freshness_pass = age is not None and 0 <= age <= 365
    report = {
        "report_version": 1,
        "competition": COMPETITION,
        "market": MARKET,
        "card_definition": CARD_DEFINITION,
        "eligible_matches": len(eligible_rows),
        "unique_candidate_fixtures": len(candidate_sources_by_fixture),
        "candidate_observations_by_source": dict(sorted(candidate_observations_by_source.items())),
        "non_overlapping_candidate_observations_by_source": dict(sorted(non_overlapping_candidate_observations_by_source.items())),
        "admitted_observations_by_source": dict(sorted(admitted_observations_by_source.items())),
        "latest_eligible_label_date": latest.isoformat() if latest else None,
        "data_age_days": age,
        "fresh_within_365_days": freshness_pass,
        **split,
        "minimum_test_matches": 50,
        "minimum_calibration_matches": 30,
        "test_sample_gap": max(0, 50 - split["test_matches"]),
        "calibration_sample_gap": max(0, 30 - split["calibration_matches"]),
        "sample_floor_met": split["test_matches"] >= 50 and split["calibration_matches"] >= 30,
        "approval_status": "research_only",
        "approval_gates_changed": False,
        "rejected_rows": dict(sorted(rejection_reasons.items())),
        "wrong_competition_rows_ignored": wrong_competition,
        "invalid_date_rows": invalid_date,
        "invalid_label_rows": invalid_label,
        "duplicate_rows": duplicate_rows,
        "source_registry": str(registry_path),
        "guardrails": [
            "Only verified written permission or an explicit compatible licence for this exact competition, card market, ML training and derived-model deployment admits a row.",
            "Every candidate source must identify its upstream providers and verify the complete rights chain.",
            "Raw candidate counts may include duplicate rows. Non-overlapping counts attribute each complete fixture exactly once, preferring an admitted source and otherwise the lexicographically first candidate source.",
            "Every admitted source must have verified zero access cost, no required subscription, no payment card, and no paid upgrade for the required scope.",
            "The chronological sample count is an acquisition audit, not a deployment approval.",
            "Brier, log loss, ECE and live market checks remain mandatory and unchanged.",
            "No missing or invalid card label is imputed.",
        ],
    }
    for row in eligible_rows:
        row.pop("_date", None)
    return report, eligible_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True,
                        help="CSV with row-level cards_source_id, cards_source_url and cards_definition.")
    parser.add_argument("--registry", type=Path,
                        default=Path("docs/league-one-cards-source-registry.json"))
    parser.add_argument("--report", type=Path, default=Path("data/league-one-cards-source-audit.json"))
    parser.add_argument("--eligible-output", type=Path, default=Path("data/league-one-cards-eligible.csv"))
    args = parser.parse_args()
    report, rows = audit(args.input, args.registry)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.eligible_output.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with args.eligible_output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({
        "report": str(args.report),
        "eligible_output": str(args.eligible_output),
        "eligible_matches": report["eligible_matches"],
        "test_matches": report["test_matches"],
        "calibration_matches": report["calibration_matches"],
        "fresh_within_365_days": report["fresh_within_365_days"],
        "approval_status": report["approval_status"],
        "rejected_rows": report["rejected_rows"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
