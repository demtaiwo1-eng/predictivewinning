"""Competition-scoped independent 1X2 model and chronological validation.

This model uses observed historical scores only. It never reads bookmaker prices.
Each competition is trained and validated separately; unsupported competitions
remain research-only. All fixtures on a date are predicted before that date's
results update the rolling team state.
"""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from predictivewinning.historical_model import HistoricalTeamModel

OUTCOMES = ("home", "draw", "away")
MIN_MATCHES = 200
MIN_DATES = 30
MIN_CALIBRATION = 30
MIN_HOLDOUT = 50
MIN_CLASS_CALIBRATION = 3
MIN_CLASS_HOLDOUT = 10
MAX_DATA_AGE_DAYS = 365


def _parse_date(value: str) -> datetime:
    raw = str(value).strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
            try:
                parsed = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        else:
            raise ValueError(f"Unsupported match date: {raw}") from None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def load_1x2_matches(path: str | Path, quarantine_path: str | Path | None = None) -> list[dict]:
    """Load settled scorelines; reconcile exact duplicates and quarantine conflicts."""
    required = {"date", "competition", "home_team", "away_team", "home_goals", "away_goals"}
    rows_by_identity, conflicted = {}, set()
    unlabelled, duplicates, conflicts = [], [], []
    today = datetime.now(timezone.utc).date()
    provenance_fields = ("source_id", "source_url", "source_license", "source_file",
                         "source_match_id", "source_commit_sha", "source_archive_sha256")
    with open(path, newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError("Historical 1X2 CSV missing columns: " + ", ".join(sorted(missing)))
        for line, raw in enumerate(reader, 2):
            try:
                date = _parse_date(raw["date"])
                competition = raw["competition"].strip()
                home, away = raw["home_team"].strip(), raw["away_team"].strip()
                if not str(raw.get("home_goals") or "").strip() or not str(raw.get("away_goals") or "").strip():
                    unlabelled.append({"csv_row": line, "date": date.date().isoformat(),
                                       "competition": competition, "home_team": home,
                                       "away_team": away, "reason": "Missing settled full-time score label."})
                    continue
                hg, ag = int(raw["home_goals"]), int(raw["away_goals"])
                if date.date() > today:
                    raise ValueError("future fixture is not a settled result")
                if not competition or not home or not away or home.casefold() == away.casefold():
                    raise ValueError("empty competition/team or identical teams")
                if hg < 0 or ag < 0:
                    raise ValueError("negative score")
                identity = (date.date(), competition.casefold(), home.casefold(), away.casefold())
                row = {"date": date, "competition": competition, "home_team": home,
                       "away_team": away, "home_goals": hg, "away_goals": ag,
                       **{key: str(raw.get(key) or "").strip() for key in provenance_fields}}
                if identity in conflicted:
                    conflicts.append({"csv_row": line, "record": row,
                                      "reason": "Fixture identity already quarantined for conflicting score labels."})
                    continue
                previous = rows_by_identity.get(identity)
                if previous is not None:
                    if (previous["home_goals"], previous["away_goals"]) == (hg, ag):
                        duplicates.append({"csv_row": line, "duplicate_record": row,
                                           "retained_record": previous,
                                           "reason": "Identical settled score; consolidated without double-counting."})
                    else:
                        del rows_by_identity[identity]
                        conflicted.add(identity)
                        conflicts.append({"csv_row": line, "conflicting_record": row,
                                          "previous_record": previous,
                                          "reason": "Conflicting settled scores for the same fixture identity; all copies excluded."})
                    continue
                rows_by_identity[identity] = row
            except Exception as exc:
                raise ValueError(f"Invalid historical 1X2 CSV row {line}: {exc}") from exc
    rows = list(rows_by_identity.values())
    rows.sort(key=lambda r: (r["date"], r["competition"].casefold(),
                             r["home_team"].casefold(), r["away_team"].casefold()))
    if (unlabelled or duplicates or conflicts) and quarantine_path is None:
        raise ValueError("Rows were quarantined or consolidated; provide quarantine_path to preserve the audit record.")
    if quarantine_path is not None:
        audit_path = Path(quarantine_path)
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        audit_path.write_text(json.dumps({
            "quarantined_unlabelled_rows": len(unlabelled),
            "consolidated_identical_duplicates": len(duplicates),
            "quarantined_conflicting_fixtures": len(conflicts),
            "unlabelled_rows": unlabelled,
            "identical_duplicates": duplicates,
            "conflicting_fixtures": conflicts,
        }, indent=2, default=str), encoding="utf-8")
    if not rows:
        raise ValueError("No eligible historical scorelines were supplied after reconciliation.")
    return rows

def _poisson(rate: float, maximum: int = 12) -> list[float]:
    values = [math.exp(-rate) * rate ** k / math.factorial(k) for k in range(maximum + 1)]
    total = sum(values)
    return [value / total for value in values]


def scoreline_1x2(home_xg: float, away_xg: float) -> list[float]:
    """Return normalized [home, draw, away] probabilities from independent scores."""
    home_scores, away_scores = _poisson(home_xg), _poisson(away_xg)
    probs = [0.0, 0.0, 0.0]
    for h, hp in enumerate(home_scores):
        for a, ap in enumerate(away_scores):
            probs[0 if h > a else 1 if h == a else 2] += hp * ap
    total = sum(probs)
    return [p / total for p in probs]


def _label(row: dict) -> int:
    return 0 if row["home_goals"] > row["away_goals"] else 1 if row["home_goals"] == row["away_goals"] else 2


def _temperature(probabilities: list[list[float]], labels: list[int]) -> float:
    """Fit one scalar temperature on calibration data only, by log-loss minimization."""
    if len(labels) < MIN_CALIBRATION or len(set(labels)) != 3:
        raise ValueError("1X2 calibration requires 30+ observations including home, draw and away.")
    def loss(temp: float) -> float:
        total = 0.0
        for row, label in zip(probabilities, labels):
            logits = [math.log(max(p, 1e-12)) / temp for p in row]
            peak = max(logits)
            denom = sum(math.exp(v - peak) for v in logits)
            total -= logits[label] - peak - math.log(denom)
        return total / len(labels)
    lo, hi = 0.25, 4.0
    ratio = (math.sqrt(5.0) - 1.0) / 2.0
    x1, x2 = hi - ratio * (hi - lo), lo + ratio * (hi - lo)
    for _ in range(100):
        if loss(x1) <= loss(x2):
            hi, x2 = x2, x1
            x1 = hi - ratio * (hi - lo)
        else:
            lo, x1 = x1, x2
            x2 = lo + ratio * (hi - lo)
    return (lo + hi) / 2.0


def apply_temperature(probabilities: list[float], temperature: float) -> list[float]:
    if not 0.25 <= float(temperature) <= 4.0:
        raise ValueError("Temperature is outside the fitted bounds.")
    logits = [math.log(max(float(p), 1e-12)) / temperature for p in probabilities]
    peak = max(logits)
    values = [math.exp(v - peak) for v in logits]
    total = sum(values)
    return [v / total for v in values]


def _metrics(probabilities: list[list[float]], labels: list[int]) -> dict:
    if not labels:
        raise ValueError("Cannot evaluate an empty holdout.")
    eps = 1e-12
    log_loss = -sum(math.log(max(probabilities[i][label], eps))
                    for i, label in enumerate(labels)) / len(labels)
    brier = sum(sum((p - (1.0 if j == labels[i] else 0.0)) ** 2
                    for j, p in enumerate(probabilities[i]))
                for i in range(len(labels))) / len(labels)
    bins = []
    for index in range(10):
        low, high = index / 10, (index + 1) / 10
        group = []
        for probs, label in zip(probabilities, labels):
            confidence = max(probs)
            if low <= confidence < high or (index == 9 and confidence == 1):
                group.append((confidence, int(probs.index(confidence) == label)))
        if group:
            bins.append({"range": f"{low:.1f}-{high:.1f}", "count": len(group),
                         "mean_confidence": sum(x[0] for x in group) / len(group),
                         "observed_accuracy": sum(x[1] for x in group) / len(group)})
    ece = sum(x["count"] / len(labels) *
              abs(x["mean_confidence"] - x["observed_accuracy"]) for x in bins)
    return {"matches": len(labels), "log_loss": log_loss, "brier_score": brier,
            "top_label_ece_10_bins": ece, "reliability_bins": bins}


def train_1x2_models(rows: list[dict]) -> dict:
    """Train per-competition models with chronological 60/20/20 validation."""
    by_competition = defaultdict(list)
    for row in rows:
        by_competition[row["competition"]].append(row)
    artifacts, reports = {}, {}
    for competition, comp_rows in sorted(by_competition.items()):
        comp_rows.sort(key=lambda r: r["date"])
        dates = sorted({r["date"].date() for r in comp_rows})
        blockers = []
        if len(comp_rows) < MIN_MATCHES:
            blockers.append(f"needs at least {MIN_MATCHES} labelled matches")
        if len(dates) < MIN_DATES:
            blockers.append(f"needs at least {MIN_DATES} distinct match dates")
        if blockers:
            reports[competition] = {"eligible": False, "reasons": blockers,
                                     "sample_count": len(comp_rows), "date_count": len(dates)}
            continue
        train_end = dates[int(len(dates) * 0.60)]
        cal_end = dates[int(len(dates) * 0.80)]
        train_rows = [r for r in comp_rows if r["date"].date() < train_end]
        cal_rows = [r for r in comp_rows if train_end <= r["date"].date() < cal_end]
        test_rows = [r for r in comp_rows if r["date"].date() >= cal_end]
        model = HistoricalTeamModel()
        cal_probs, cal_labels, test_probs, test_labels = [], [], [], []
        grouped = defaultdict(list)
        for row in comp_rows:
            grouped[row["date"].date()].append(row)
        for match_date in sorted(grouped):
            day = grouped[match_date]
            day_predictions = []
            for row in day:
                estimate = model.predict(row["home_team"], row["away_team"])
                day_predictions.append(scoreline_1x2(estimate["home_xg"], estimate["away_xg"]))
            if train_end <= match_date < cal_end:
                cal_probs.extend(day_predictions)
                cal_labels.extend(_label(r) for r in day)
            elif match_date >= cal_end:
                test_probs.extend(day_predictions)
                test_labels.extend(_label(r) for r in day)
            for row in day:
                model.update(row)
        if len(cal_rows) < MIN_CALIBRATION or len(cal_probs) != len(cal_labels) or len(set(cal_labels)) != 3:
            blockers.append("calibration slice lacks 30+ observations across all three outcomes")
        if len(test_rows) < MIN_HOLDOUT:
            blockers.append(f"holdout needs at least {MIN_HOLDOUT} matches")
        for label, name in enumerate(OUTCOMES):
            if cal_labels.count(label) < MIN_CLASS_CALIBRATION:
                blockers.append(f"calibration slice has insufficient {name} outcomes")
            if test_labels.count(label) < MIN_CLASS_HOLDOUT:
                blockers.append(f"holdout has fewer than {MIN_CLASS_HOLDOUT} {name} outcomes")
        if blockers:
            reports[competition] = {"eligible": False, "reasons": blockers,
                                     "sample_count": len(comp_rows), "train": len(train_rows),
                                     "calibration": len(cal_rows), "holdout": len(test_rows)}
            continue
        temperature = _temperature(cal_probs, cal_labels)
        calibrated = [apply_temperature(p, temperature) for p in test_probs]
        raw_metrics, calibrated_metrics = _metrics(test_probs, test_labels), _metrics(calibrated, test_labels)
        train_counts = [sum(1 for r in train_rows if _label(r) == label) for label in range(3)]
        total_train = sum(train_counts)
        baseline = [[count / total_train for count in train_counts] for _ in test_labels]
        baseline_metrics = _metrics(baseline, test_labels)
        latest = max(r["date"] for r in comp_rows).date()
        age_days = (datetime.now(timezone.utc).date() - latest).days
        if age_days < 0 or age_days > MAX_DATA_AGE_DAYS:
            blockers.append(f"latest labelled result is {age_days} days old; maximum is {MAX_DATA_AGE_DAYS}")
        if calibrated_metrics["log_loss"] >= baseline_metrics["log_loss"]:
            blockers.append("calibrated holdout log loss did not beat the training-rate baseline")
        if calibrated_metrics["brier_score"] >= baseline_metrics["brier_score"]:
            blockers.append("calibrated holdout Brier score did not beat the training-rate baseline")
        if calibrated_metrics["top_label_ece_10_bins"] > raw_metrics["top_label_ece_10_bins"]:
            blockers.append("calibration worsened holdout top-label ECE compared with raw model probabilities")
        eligible = not blockers
        reports[competition] = {
            "eligible": eligible, "reasons": blockers, "sample_count": len(comp_rows),
            "train": len(train_rows), "calibration": len(cal_rows), "holdout": len(test_rows),
            "train_end_date_exclusive": train_end.isoformat(),
            "calibration_end_date_exclusive": cal_end.isoformat(),
            "latest_label_date": latest.isoformat(), "label_age_days": age_days,
            "calibration_temperature": temperature, "raw_holdout": raw_metrics,
            "calibrated_holdout": calibrated_metrics, "training_rate_baseline": baseline_metrics,
            "outcome_counts": {name: test_labels.count(i) for i, name in enumerate(OUTCOMES)},
        }
        if eligible:
            artifacts[competition] = {
                "model": model.to_dict(), "temperature": temperature,
                "latest_label_date": latest.isoformat(), "validation": reports[competition],
                "model_version": "competition-1x2-poisson-elo-v1",
            }
    return {"status": "evaluated", "method": "competition-scoped prequential Poisson scoreline model; chronological 60/20/20; calibration temperature fitted only on middle slice; final holdout not used for tuning",
            "competitions": reports, "eligible_competitions": sorted(artifacts),
            "models": artifacts}


def predict_1x2(artifact: dict, competition: str, home_team: str, away_team: str,
                team_aliases: dict | None = None) -> dict:
    """Return approved calibrated probabilities only for a validated exact competition."""
    entry = artifact.get("models", {}).get(competition)
    if not entry:
        return {"eligible": False, "reason": "No independently validated model for this exact competition."}
    if not isinstance(entry.get("validation"), dict) or entry["validation"].get("eligible") is not True:
        return {"eligible": False, "reason": "Stored competition model has no explicit passing calibration/holdout validation record."}
    model = HistoricalTeamModel.from_dict(entry["model"])
    aliases = (team_aliases or {}).get(competition, {})
    home_model_key = aliases.get(home_team, home_team)
    away_model_key = aliases.get(away_team, away_team)
    home_state = model.teams.get(home_model_key)
    away_state = model.teams.get(away_model_key)
    if not home_state or len(home_state.home_for) < 5:
        return {"eligible": False, "reason": "Home team lacks five prior home-result observations in this competition.",
                "home_team_model_key": home_model_key}
    if not away_state or len(away_state.away_for) < 5:
        return {"eligible": False, "reason": "Away team lacks five prior away-result observations in this competition.",
                "away_team_model_key": away_model_key}
    estimate = model.predict(home_model_key, away_model_key)
    raw = scoreline_1x2(estimate["home_xg"], estimate["away_xg"])
    calibrated = apply_temperature(raw, float(entry["temperature"]))
    return {"eligible": True, "competition": competition, "home_team": home_team,
            "away_team": away_team, "home_team_model_key": home_model_key,
            "away_team_model_key": away_model_key, "raw_probabilities": dict(zip(OUTCOMES, raw)),
            "calibrated_probabilities": dict(zip(OUTCOMES, calibrated)),
            "model_version": entry["model_version"],
            "latest_label_date": entry["latest_label_date"],
            "validation": entry["validation"]}


def write_artifact(path: str | Path, report: dict) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, separators=(",", ":")), encoding="utf-8")
