"""Exact SportyBet market/price reconciliation for the current captured snapshot.

This stage validates identity, activity, freshness, kickoff and price consistency.
It never relaxes model gates, requests share codes, or places wagers.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path


MAX_SNAPSHOT_AGE_SECONDS = 15 * 60
MIN_VALID_ODDS = 1.01
MAX_VALID_ODDS = 1000.0
MIN_SELECTION_ODDS = 2.80
MAX_SELECTION_ODDS = 3.60


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp must include an explicit timezone offset: {value}")
    return parsed.astimezone(timezone.utc)


def spec_key(value):
    return "" if value in (None, "") else str(value).strip()


def index_snapshot(snapshot):
    index = {}
    for fixture in snapshot.get("fixtures", []):
        event_id = str(fixture.get("event_id") or "")
        for market in fixture.get("markets", []):
            market_id = str(market.get("market_id") or "")
            for outcome in market.get("outcomes", []):
                key = (event_id, market_id, spec_key(market.get("specifier")),
                       str(outcome.get("outcome_id") or ""))
                index.setdefault(key, []).append((fixture, market, outcome))
    return index


def validate(snapshot, scan, now=None):
    now = now or datetime.now(timezone.utc)
    reasons_global = []
    try:
        captured = parse_time(snapshot["captured_at"])
        age = (now.astimezone(timezone.utc) - captured).total_seconds()
        if age < -60:
            reasons_global.append("snapshot timestamp is in the future")
        elif age > MAX_SNAPSHOT_AGE_SECONDS:
            reasons_global.append("snapshot is older than 15 minutes")
    except (KeyError, TypeError, ValueError):
        age = None
        reasons_global.append("snapshot timestamp is missing or invalid")

    lookup = index_snapshot(snapshot)
    candidates = list(scan.get("approved_selections", [])) + list(scan.get("research_only", []))
    results = []
    for candidate in candidates:
        key = (str(candidate.get("event_id") or ""),
               str(candidate.get("market_id") or ""),
               spec_key(candidate.get("specifier")),
               str(candidate.get("outcome_id") or ""))
        matches = lookup.get(key, [])
        reasons = list(reasons_global)
        if not (key[0] and key[1] and key[3]):
            reasons.append("event, market or outcome identifier is missing")
        if len(matches) != 1:
            reasons.append("market identity is missing or ambiguous in captured snapshot")
            fixture = market = outcome = None
        else:
            fixture, market, outcome = matches[0]
            if str(fixture.get("status", "")).casefold() not in ("not start", "not_started", "not started", "0"):
                reasons.append("fixture is not confirmed upcoming")
            try:
                kickoff = parse_time(fixture.get("kickoff"))
                if kickoff <= now.astimezone(timezone.utc):
                    reasons.append("fixture kickoff has passed")
            except (TypeError, ValueError):
                try:
                    kickoff_ms = int(fixture.get("kickoff_ms") or 0)
                    if not kickoff_ms or kickoff_ms / 1000 <= now.timestamp():
                        reasons.append("fixture kickoff is missing or has passed")
                except (TypeError, ValueError):
                    reasons.append("fixture kickoff is missing or invalid")
            if market.get("status") not in (0, "0"):
                reasons.append("market is not active or status is missing")
            if outcome.get("active") is not True:
                reasons.append("outcome is not active")
            try:
                live_odds = float(outcome.get("odds"))
                if not math.isfinite(live_odds) or not MIN_VALID_ODDS <= live_odds <= MAX_VALID_ODDS:
                    reasons.append("live odds are outside valid decimal-price bounds")
                elif not MIN_SELECTION_ODDS <= live_odds <= MAX_SELECTION_ODDS:
                    reasons.append("live odds are outside the required 2.80–3.60 selection range")
            except (TypeError, ValueError):
                live_odds = None
                reasons.append("live odds are missing or invalid")
            try:
                scanned_odds = float(candidate.get("odds"))
                if live_odds is None or not math.isclose(live_odds, scanned_odds, rel_tol=0, abs_tol=1e-9):
                    reasons.append("scanned price does not match captured live price")
            except (TypeError, ValueError):
                reasons.append("scanned price is missing or invalid")
        gate = candidate.get("model_validation")
        if not isinstance(gate, dict) or gate.get("passed") is not True:
            reasons.append("historical model validation gate has not passed")
        try:
            probability = float(candidate.get("model_probability"))
            if not 0 < probability < 1:
                raise ValueError()
            ev = probability * float(candidate.get("odds")) - 1
            if ev <= 0:
                reasons.append("expected value is not positive at captured price")
        except (TypeError, ValueError):
            ev = None
            reasons.append("model probability or price cannot support expected-value calculation")

        market_blockers = {
            "snapshot timestamp is in the future", "snapshot is older than 15 minutes",
            "snapshot timestamp is missing or invalid", "event, market or outcome identifier is missing", "fixture is not confirmed upcoming",
            "fixture kickoff has passed", "fixture kickoff is missing or invalid",
            "fixture kickoff is missing or has passed", "market is not active or status is missing",
            "outcome is not active", "live odds are outside valid decimal-price bounds",
            "live odds are missing or invalid", "live odds are outside the required 2.80–3.60 selection range",
            "scanned price does not match captured live price",
            "scanned price is missing or invalid",
        }
        market_integrity_passed = len(matches) == 1 and not any(reason in market_blockers for reason in reasons)
        model_gate_passed = isinstance(gate, dict) and gate.get("passed") is True
        positive_ev = ev is not None and ev > 0

        results.append({
            "event_id": key[0], "market_id": key[1], "specifier": key[2],
            "outcome_id": key[3],
            "fixture": " - ".join(filter(None, [
                (fixture or {}).get("home"), (fixture or {}).get("away")])),
            "market_name": (market or {}).get("name", candidate.get("market_name")),
            "selection": (outcome or {}).get("name", candidate.get("selection")),
            "captured_odds": (outcome or {}).get("odds"),
            "model_probability": candidate.get("model_probability"),
            "expected_value": round(ev, 6) if ev is not None else None,
            "model_market_key": candidate.get("model_market_key"),
            "price_identity_valid": len(matches) == 1 and not any(
                phrase in reasons for phrase in (
                    "one or more exact market identifiers are missing",
                    "market identity is missing or ambiguous in captured snapshot",
                    "scanned price does not match captured live price",
                    "live odds are missing or invalid")),
            "market_integrity_passed": market_integrity_passed,
            "model_validation_passed": model_gate_passed,
            "positive_expected_value": positive_ev,
            "eligible_for_share_code": not reasons,
            "blockers": reasons,
        })

    eligible = [r for r in results if r["eligible_for_share_code"]]
    return {
        "source": snapshot.get("source"),
        "captured_at": snapshot.get("captured_at"),
        "validated_at": now.astimezone(timezone.utc).isoformat(),
        "snapshot_age_seconds": round(age, 2) if age is not None else None,
        "fixture_count": snapshot.get("fixture_count", len(snapshot.get("fixtures", []))),
        "candidate_count": len(candidates),
        "exact_market_matches": sum(r["price_identity_valid"] for r in results),
        "eligible_selection_count": len(eligible),
        "blocked_selection_count": len(results) - len(eligible),
        "selections": results,
        "share_code_requested": False,
        "wager_placed": False,
        "next_action": "No share code requested: only proceed when at least one selection passes every identity, freshness, price and historical validation gate."
        if not eligible else "Eligible selections exist; a separate explicit share-code request may now be evaluated.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--scan", required=True)
    parser.add_argument("--output", default="data/market-price-validation.json")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    scan = json.loads(Path(args.scan).read_text(encoding="utf-8"))
    report = validate(snapshot, scan)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "candidate_count", "exact_market_matches", "eligible_selection_count",
        "blocked_selection_count", "share_code_requested", "wager_placed")}, indent=2))


if __name__ == "__main__":
    main()

# Trigger a fresh branch-level live-pipeline validation run; selection thresholds are unchanged.
