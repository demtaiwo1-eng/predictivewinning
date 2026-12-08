#!/usr/bin/env python3
"""Tune event-rate hyperparameters on an early validation window, then evaluate once.

The latest chronological 20% remains untouched by hyperparameter selection.
Deployment gates and their thresholds are not modified. The tuned artifact is
written separately and must be reviewed before any production promotion.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from predictivewinning.data_licensing import validate_license_manifest
from predictivewinning.independent_event_model import load_event_matches, train_event_model

DEFAULT_DECAY = 0.94
DEFAULT_SHRINKAGE = 5.0
MIN_VALIDATION_COHORTS = 3
MIN_VALIDATION_MATCHES = 100


def validation_score(report: dict) -> dict:
    """Aggregate validation skill only; this score is not an approval gate."""
    improvements = []
    total_matches = 0
    for competition, markets in report.get("competition_metrics", {}).items():
        for market, metric in markets.items():
            if not isinstance(metric, dict):
                continue
            calibrated = metric.get("calibrated")
            baseline = metric.get("training_base_rate_baseline")
            if not isinstance(calibrated, dict) or not isinstance(baseline, dict):
                continue
            n = int(calibrated.get("count") or 0)
            calibration_n = int(metric.get("calibration_sample_count", metric.get("calibration_matches", 0)) or 0)
            brier, base_brier = calibrated.get("brier"), baseline.get("brier")
            log_loss, base_log_loss = calibrated.get("log_loss"), baseline.get("log_loss")
            ece = calibrated.get("ece_10_bins")
            values = (brier, base_brier, log_loss, base_log_loss, ece)
            if n < 25 or calibration_n < 30 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
                continue
            if base_brier <= 0 or base_log_loss <= 0:
                continue
            brier_skill = (base_brier - brier) / base_brier
            log_loss_skill = (base_log_loss - log_loss) / base_log_loss
            # Negative skill is retained as a penalty, not hidden by filtering.
            score = 0.5 * brier_skill + 0.5 * log_loss_skill - 0.2 * ece
            improvements.append({
                "competition": competition,
                "market": market,
                "validation_matches": n,
                "calibration_matches": calibration_n,
                "brier_skill": brier_skill,
                "log_loss_skill": log_loss_skill,
                "ece": ece,
                "score": score,
            })
            total_matches += n
    cohorts = len(improvements)
    adequate = cohorts >= MIN_VALIDATION_COHORTS and total_matches >= MIN_VALIDATION_MATCHES
    return {
        "adequate_evidence": adequate,
        "cohort_count": cohorts,
        "validation_matches": total_matches,
        "mean_score": sum(x["score"] for x in improvements) / cohorts if cohorts else None,
        "cohorts": improvements,
        "reason": None if adequate else (
            f"Need at least {MIN_VALIDATION_COHORTS} market/competition cohorts "
            f"and {MIN_VALIDATION_MATCHES} combined validation predictions; "
            f"found {cohorts} cohorts and {total_matches} predictions."
        ),
    }


def select_candidate(candidates: list[dict]) -> tuple[dict | None, str]:
    """Select only a candidate with adequate evidence and positive aggregate skill."""
    adequate = [x for x in candidates if x.get("validation", {}).get("adequate_evidence")]
    positive = [
        x for x in adequate
        if isinstance(x["validation"].get("mean_score"), (int, float))
        and math.isfinite(x["validation"]["mean_score"])
        and x["validation"]["mean_score"] > 0
    ]
    if positive:
        chosen = max(positive, key=lambda x: x["validation"]["mean_score"])
        return chosen, "Best adequately sampled candidate with positive aggregate validation skill."
    if adequate:
        return None, "Adequate validation samples were available, but every candidate scored at or below the training baseline; retained existing defaults."
    return None, "Insufficient independent validation evidence; retained the existing defaults."


def parse_grid(value: str, cast):
    try:
        values = [cast(part.strip()) for part in value.split(",") if part.strip()]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    if not values:
        raise argparse.ArgumentTypeError("Grid must contain at least one value.")
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--license-manifest", type=Path, default=Path("docs/combined-noncommercial-license-manifest.json"))
    parser.add_argument("--decays", default="0.86,0.90,0.94,0.98")
    parser.add_argument("--shrinkages", default="1,3,7,15")
    parser.add_argument("--report", type=Path, default=Path("data/independent-event-report-tuned.json"))
    parser.add_argument("--model", type=Path, default=Path("data/independent-event-model-tuned.json"))
    parser.add_argument("--experiment-report", type=Path, default=Path("data/market-model-experiment.json"))
    parser.add_argument("--future-quarantine-report", type=Path, default=Path("data/future-dated-training-rows-quarantine.json"))
    args = parser.parse_args()

    licence = validate_license_manifest(args.license_manifest)
    rows = load_event_matches(args.input, quarantine_path=args.future_quarantine_report)
    unique_dates = sorted({row["date"].date() for row in rows})
    cutoff_index = int(len(unique_dates) * 0.60)
    if cutoff_index < 1 or cutoff_index >= len(unique_dates):
        raise ValueError("Not enough distinct dates for a chronological tuning window.")
    cutoff = unique_dates[cutoff_index]
    tuning_rows = [row for row in rows if row["date"].date() < cutoff]
    if len(tuning_rows) < 200:
        raise ValueError("The early tuning window has fewer than 200 rows; collect more licensed history.")

    decays = parse_grid(args.decays, float)
    shrinkages = parse_grid(args.shrinkages, float)
    if any(not 0 < value <= 1 for value in decays):
        raise ValueError("Every decay must be in (0, 1].")
    if any(value < 0 or not math.isfinite(value) for value in shrinkages):
        raise ValueError("Every shrinkage must be finite and non-negative.")

    candidates = []
    for decay in decays:
        for shrinkage in shrinkages:
            entry = {"decay": decay, "shrinkage": shrinkage}
            try:
                validation = train_event_model(tuning_rows, decay=decay, shrinkage=shrinkage)
                entry["validation"] = validation_score(validation)
            except (ValueError, ArithmeticError, KeyError) as exc:
                entry["validation"] = {"adequate_evidence": False, "reason": str(exc)}
            candidates.append(entry)

    adequate_candidates = [x for x in candidates if x["validation"].get("adequate_evidence")]
    chosen, selection_reason = select_candidate(candidates)
    if chosen:
        selected_decay, selected_shrinkage = chosen["decay"], chosen["shrinkage"]
    else:
        selected_decay, selected_shrinkage = DEFAULT_DECAY, DEFAULT_SHRINKAGE

    final = train_event_model(rows, decay=selected_decay, shrinkage=selected_shrinkage)
    model = final.pop("model")
    final["experiment_selection"] = {
        "selected_decay": selected_decay,
        "selected_shrinkage": selected_shrinkage,
        "selection_reason": selection_reason,
        "tuning_cutoff_exclusive": cutoff.isoformat(),
        "final_test_policy": "Hyperparameters were selected using only rows before the 60% date cutoff. The final model report's later chronological calibration and test slices were not used for selection.",
        "approval_gates_changed": False,
        "licence_scope": licence["use_scope"],
    }
    experiment = {
        "experiment_version": 1,
        "tuning_cutoff_exclusive": cutoff.isoformat(),
        "tuning_rows": len(tuning_rows),
        "total_rows": len(rows),
        "candidate_count": len(candidates),
        "adequate_validation_candidate_count": len(adequate_candidates),
        "qualified_candidate_count": sum(
            1 for x in candidates
            if x["validation"].get("adequate_evidence")
            and isinstance(x["validation"].get("mean_score"), (int, float))
            and math.isfinite(x["validation"]["mean_score"])
            and x["validation"]["mean_score"] > 0
        ),
        "selected": {"decay": selected_decay, "shrinkage": selected_shrinkage},
        "selection_reason": selection_reason,
        "candidates": candidates,
        "final_test_is_untouched_by_tuning": True,
        "approval_gates_changed": False,
        "warning": "Research experiment only. Review the final chronological market gates; this script does not approve fixtures or request a booking code.",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.model.parent.mkdir(parents=True, exist_ok=True)
    args.experiment_report.parent.mkdir(parents=True, exist_ok=True)
    args.future_quarantine_report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(final, indent=2, default=str), encoding="utf-8")
    args.model.write_text(json.dumps(model.to_dict(), indent=2), encoding="utf-8")
    args.experiment_report.write_text(json.dumps(experiment, indent=2), encoding="utf-8")
    print(json.dumps({
        "experiment_report": str(args.experiment_report),
        "final_report": str(args.report),
        "model": str(args.model),
        "selected_decay": selected_decay,
        "selected_shrinkage": selected_shrinkage,
        "adequate_validation_candidates": len(adequate_candidates),
        "positive_skill_candidates": sum(
            1 for x in candidates
            if x["validation"].get("adequate_evidence")
            and isinstance(x["validation"].get("mean_score"), (int, float))
            and math.isfinite(x["validation"]["mean_score"])
            and x["validation"]["mean_score"] > 0
        ),
        "final_market_gates_passed": sum(
            1 for values in final.get("competition_metrics", {}).values()
            for key, metric in values.items()
            if isinstance(metric, dict) and isinstance(metric.get("deployment_gate"), dict)
            and metric["deployment_gate"].get("passed") is True
        ),
        "approval_gates_changed": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
