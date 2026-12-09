#!/usr/bin/env python3
"""Research-only first-half logistic candidate experiment.

This script compares a regularized logistic model with the existing independent
Poisson-rate model on a prequential chronological train/calibration/test split.
It never changes production model gates or authorizes betting selections.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.independent_event_model import IndependentEventModel

LINES = (0.5, 1.5)
FEATURE_NAME = "first_half_goals"


def _optional_float(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        result = float(text)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result >= 0 else None


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for raw in csv.DictReader(stream):
            try:
                match_date = date.fromisoformat(str(raw.get("date", "")).strip())
            except ValueError:
                continue
            competition = str(raw.get("competition", "")).strip()
            home = str(raw.get("home_team", "")).strip()
            away = str(raw.get("away_team", "")).strip()
            if not competition or not home or not away:
                continue
            row = {
                "date": match_date,
                "competition": competition,
                "home_team": home,
                "away_team": away,
                "home_corners": _optional_float(raw.get("home_corners")),
                "away_corners": _optional_float(raw.get("away_corners")),
                "home_cards": _optional_float(raw.get("home_cards")),
                "away_cards": _optional_float(raw.get("away_cards")),
                "half_time_home_goals": _optional_float(raw.get("half_time_home_goals")),
                "half_time_away_goals": _optional_float(raw.get("half_time_away_goals")),
                "first5_goal": None,
            }
            first5 = str(raw.get("first5_goal", "")).strip()
            if first5 in {"0", "1"}:
                row["first5_goal"] = int(first5)
            rows.append(row)
    return sorted(rows, key=lambda row: (row["competition"], row["date"], row["home_team"], row["away_team"]))


def feature_vector(prediction: dict[str, Any]) -> list[float] | None:
    home_rate = prediction.get("home_first_half_goals_rate")
    away_rate = prediction.get("away_first_half_goals_rate")
    if home_rate is None or away_rate is None:
        return None
    home_rate, away_rate = max(0.0, float(home_rate)), max(0.0, float(away_rate))
    total = home_rate + away_rate
    sample = prediction.get("team_sample") or {}
    return [
        math.log1p(total),
        math.log1p(home_rate),
        math.log1p(away_rate),
        math.log1p(max(0, int(sample.get("home", 0)))),
        math.log1p(max(0, int(sample.get("away", 0)))),
        home_rate / total if total else 0.5,
    ]


def _sigmoid(values: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(values, -30.0, 30.0)))


def fit_logistic(features: list[list[float]], labels: list[int], l2: float = 2.0) -> dict[str, Any]:
    x = np.asarray(features, dtype=float)
    y = np.asarray(labels, dtype=float)
    mean = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale < 1e-8] = 1.0
    z = np.column_stack([np.ones(len(x)), (x - mean) / scale])
    weights = np.zeros(z.shape[1], dtype=float)
    for _ in range(4000):
        probabilities = _sigmoid(z @ weights)
        gradient = z.T @ (probabilities - y) / len(y)
        gradient[1:] += l2 * weights[1:] / len(y)
        weights -= 0.05 * gradient
    return {"weights": weights.tolist(), "mean": mean.tolist(), "scale": scale.tolist()}


def predict_logistic(model: dict[str, Any], features: list[list[float]]) -> list[float]:
    x = np.asarray(features, dtype=float)
    mean = np.asarray(model["mean"], dtype=float)
    scale = np.asarray(model["scale"], dtype=float)
    weights = np.asarray(model["weights"], dtype=float)
    z = np.column_stack([np.ones(len(x)), (x - mean) / scale])
    return _sigmoid(z @ weights).tolist()


def fit_platt(probabilities: list[float], labels: list[int]) -> dict[str, float]:
    p = np.clip(np.asarray(probabilities, dtype=float), 1e-6, 1 - 1e-6)
    y = np.asarray(labels, dtype=float)
    x = np.log(p / (1 - p))
    z = np.column_stack([np.ones(len(x)), x])
    weights = np.asarray([0.0, 1.0])
    for _ in range(100):
        fitted = _sigmoid(z @ weights)
        gradient = z.T @ (fitted - y) / len(y)
        gradient[1] += 0.002 * (weights[1] - 1.0)
        curvature = fitted * (1 - fitted)
        hessian = z.T @ (z * curvature[:, None]) / len(y)
        hessian += np.diag([1e-9, 0.002 + 1e-9])
        step = np.linalg.solve(hessian, gradient)
        weights -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return {"intercept": float(weights[0]), "slope": float(weights[1])}


def apply_platt(model: dict[str, float], probabilities: list[float]) -> list[float]:
    p = np.clip(np.asarray(probabilities, dtype=float), 1e-6, 1 - 1e-6)
    logits = np.log(p / (1 - p))
    return _sigmoid(model["intercept"] + model["slope"] * logits).tolist()


def score(probabilities: list[float], labels: list[int]) -> dict[str, float | int]:
    p = np.clip(np.asarray(probabilities, dtype=float), 1e-8, 1 - 1e-8)
    y = np.asarray(labels, dtype=float)
    brier = float(np.mean((p - y) ** 2))
    log_loss = float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
    ece = 0.0
    for index in range(10):
        mask = (p >= index / 10) & (p < (index + 1) / 10 if index < 9 else p <= 1)
        if np.any(mask):
            ece += float(mask.mean() * abs(p[mask].mean() - y[mask].mean()))
    return {"count": int(len(y)), "brier": brier, "log_loss": log_loss, "ece": ece}


def _phase_for(day: date, train_end: date, calibration_end: date) -> str:
    if day < train_end:
        return "train"
    if day < calibration_end:
        return "calibration"
    return "test"


def _market_key(line: float) -> str:
    return f"first_half_goals_over_{str(line).replace('.', '_')}"


def _gate(raw: dict[str, Any], calibrated: dict[str, Any], baseline: dict[str, Any],
          calibration_count: int, data_age_days: int) -> tuple[bool, list[str]]:
    reasons = []
    if raw["count"] < 50:
        reasons.append("fewer than 50 untouched chronological holdout matches")
    if calibration_count < 30:
        reasons.append("fewer than 30 calibration matches")
    if calibrated["brier"] >= baseline["brier"]:
        reasons.append("Brier score does not beat training-rate baseline")
    if calibrated["log_loss"] >= baseline["log_loss"]:
        reasons.append("log loss does not beat training-rate baseline")
    if calibrated["ece"] > 0.05:
        reasons.append("ECE exceeds 0.05")
    if calibrated["brier"] > raw["brier"]:
        reasons.append("calibration worsens out-of-sample Brier score versus raw model")
    if calibrated["log_loss"] > raw["log_loss"]:
        reasons.append("calibration worsens out-of-sample log loss versus raw model")
    if data_age_days > 365:
        reasons.append("historical data is older than 365 days")
    return not reasons, reasons


def experiment(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_competition: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_competition[row["competition"]].append(row)

    output = {}
    for competition, competition_rows in sorted(by_competition.items()):
        dates = sorted({row["date"] for row in competition_rows})
        if len(dates) < 10:
            continue
        train_end = dates[max(1, int(len(dates) * 0.60))]
        calibration_end = dates[max(2, int(len(dates) * 0.80))]
        model = IndependentEventModel(decay=0.94, shrinkage=5.0)
        samples: dict[str, list[dict[str, Any]]] = {"train": [], "calibration": [], "test": []}
        latest_label_date = None

        by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
        for row in competition_rows:
            by_day[row["date"]].append(row)

        for day in sorted(by_day):
            batch = by_day[day]
            phase = _phase_for(day, train_end, calibration_end)
            # All fixtures on the same date are predicted before any same-day
            # labels are admitted to the rolling team state.
            for row in batch:
                home_ht = row.get("half_time_home_goals")
                away_ht = row.get("half_time_away_goals")
                if home_ht is None or away_ht is None:
                    continue
                try:
                    prediction = model.predict(competition, row["home_team"], row["away_team"])
                except ValueError:
                    continue
                vector = feature_vector(prediction)
                if vector is None:
                    continue
                latest_label_date = max(latest_label_date or day, day)
                record = {
                    "features": vector,
                    "labels": {line: int(home_ht + away_ht > line) for line in LINES},
                    "poisson": {line: float(prediction[_market_key(line)]) for line in LINES},
                }
                samples[phase].append(record)
            # Strict frozen holdout: only the first 60% train slice may
            # update the feature model. Calibration and final test labels are
            # never admitted to this model state.
            if phase == "train":
                for row in batch:
                    model.update(row)

        if latest_label_date is None:
            continue
        data_age_days = max(0, (date.today() - latest_label_date).days)
        market_results = {}
        for line in LINES:
            train = [item for item in samples["train"]]
            calibration = [item for item in samples["calibration"]]
            test = [item for item in samples["test"]]
            y_train = [item["labels"][line] for item in train]
            y_cal = [item["labels"][line] for item in calibration]
            y_test = [item["labels"][line] for item in test]
            if len(y_train) < 100 or len(y_cal) < 30 or len(y_test) < 50 or len(set(y_train)) < 2:
                market_results[_market_key(line)] = {
                    "passed": False,
                    "train_matches": len(y_train),
                    "calibration_matches": len(y_cal),
                    "test_matches": len(y_test),
                    "reasons": ["insufficient chronological samples to run logistic candidate"],
                }
                continue

            train_x = [item["features"] for item in train]
            calibration_x = [item["features"] for item in calibration]
            test_x = [item["features"] for item in test]
            logistic = fit_logistic(train_x, y_train)
            logistic_cal_raw = predict_logistic(logistic, calibration_x)
            logistic_test_raw = predict_logistic(logistic, test_x)
            logistic_platt = fit_platt(logistic_cal_raw, y_cal)
            logistic_test_cal = apply_platt(logistic_platt, logistic_test_raw)

            poisson_cal_raw = [item["poisson"][line] for item in calibration]
            poisson_test_raw = [item["poisson"][line] for item in test]
            poisson_platt = fit_platt(poisson_cal_raw, y_cal)
            poisson_test_cal = apply_platt(poisson_platt, poisson_test_raw)

            baseline_probability = float(np.mean(y_train))
            baseline = score([baseline_probability] * len(y_test), y_test)
            logistic_raw = score(logistic_test_raw, y_test)
            logistic_calibrated = score(logistic_test_cal, y_test)
            poisson_raw = score(poisson_test_raw, y_test)
            poisson_calibrated = score(poisson_test_cal, y_test)
            passed, reasons = _gate(
                logistic_raw, logistic_calibrated, baseline, len(y_cal), data_age_days
            )
            poisson_passed, poisson_reasons = _gate(
                poisson_raw, poisson_calibrated, baseline, len(y_cal), data_age_days
            )
            market_results[_market_key(line)] = {
                "passed": passed,
                "poisson_passed": poisson_passed,
                "poisson_reasons": poisson_reasons,
                "train_matches": len(y_train),
                "calibration_matches": len(y_cal),
                "test_matches": len(y_test),
                "data_age_days": data_age_days,
                "baseline": baseline,
                "logistic_raw": logistic_raw,
                "logistic_calibrated": logistic_calibrated,
                "poisson_raw": poisson_raw,
                "poisson_calibrated": poisson_calibrated,
                "reasons": reasons,
                "promotion_status": "research_only_not_used_by_production_model",
            }
        output[competition] = market_results

    return {
        "experiment": "first_half_team_rate_logistic_vs_poisson",
        "purpose": "Research only; never changes production gates or authorizes selections.",
        "split": "strict frozen chronological 60% train / 20% calibration / 20% final holdout; only train labels update model state; calibration fits Platt scaling; calibration and test labels never update features",
        "competition_count": len(output),
        "logistic_passed_market_count": sum(
            1 for markets in output.values() for market in markets.values()
            if market.get("passed") is True
        ),
        "strict_frozen_poisson_passed_market_count": sum(
            1 for markets in output.values() for market in markets.values()
            if market.get("poisson_passed") is True
        ),
        "competitions": output,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = experiment(load_rows(args.input))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "competitions": result["competition_count"],
        "logistic_passed_markets": result["logistic_passed_market_count"],
        "strict_frozen_poisson_passed_markets": result["strict_frozen_poisson_passed_market_count"],
        "promotion_status": "research_only_not_used_by_production_model",
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
