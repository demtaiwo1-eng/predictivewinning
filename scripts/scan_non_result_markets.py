"""Scan live SportyBet corners/cards/first-half markets against validated event-model gates.

This script never books. It writes only model-qualified selections to the approved
selection file; unvalidated estimates are retained separately for research.
"""
from __future__ import annotations
import argparse
import json
import math
import re
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.independent_event_model import IndependentEventModel, load_model_artifact
from predictivewinning.sportybet import SportyBetClient, SportyBetError

MIN_ODDS = 1.50
MAX_ODDS = 6.00
APPROVAL_MIN_ODDS = 2.80
APPROVAL_MAX_ODDS = 3.60
SELECTION_LIMIT = 12
def _capture_time(snapshot):
    raw = snapshot.get("captured_at")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return None
    return value.astimezone(timezone.utc)


def _kickoff_time(fixture):
    try:
        milliseconds = int(fixture.get("kickoff_ms"))
        if milliseconds <= 0:
            return None
        return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def market_feature(name: str):
    value = name.casefold()
    if "corner" in value:
        return "corners"
    if "card" in value:
        return "cards"
    if "1st half" in value or "first half" in value:
        return "first_half_goals"
    return None


def market_line(specifier):
    match = re.search(r"(?:^|[;,])\s*total=([0-9]+(?:\.[0-9]+)?)", str(specifier or ""))
    return float(match.group(1)) if match else None


def la_liga_cards_source_rights_verified(registry):
    if not isinstance(registry, dict):
        return False
    sources = registry.get("sources") or []
    mappings = registry.get("row_provider_mappings") or {}
    for row_provider, mapping in mappings.items():
        if not isinstance(mapping, dict) or mapping.get("field_level_source_verified") is not True:
            continue
        if not str(mapping.get("evidence_url") or "").strip():
            continue
        source_id = mapping.get("cards_source_id")
        source = next((item for item in sources if item.get("source_id") == source_id), None)
        if not isinstance(source, dict):
            continue
        if (
            source.get("rights_status") == "verified_written_permission"
            and source.get("machine_learning_training") is True
            and source.get("derived_model_deployment") is True
            and source.get("competition") == "ESP_1_la-liga"
            and source.get("market") == "cards_over_2_5"
            and source.get("card_definition") == "yellow_plus_red"
            and str(source.get("permission_evidence_url") or "").strip()
            and str(source.get("source_url") or "").strip()
            and str(source.get("license") or "").strip()
        ):
            return True
    return False


def scan(snapshot, model, source_registry=None):
    approved, research, blocked, rights_blocked = [], [], [], []
    la_liga_cards_rights_ok = la_liga_cards_source_rights_verified(source_registry)
    captured_at = _capture_time(snapshot)
    now = datetime.now(timezone.utc)
    snapshot_age_seconds = (now - captured_at).total_seconds() if captured_at else None
    if captured_at is None:
        raw_capture = snapshot.get("captured_at")
        try:
            parsed_capture = datetime.fromisoformat(raw_capture.replace("Z", "+00:00")) if isinstance(raw_capture, str) else None
        except ValueError:
            parsed_capture = None
        if parsed_capture is not None and (parsed_capture.tzinfo is None or parsed_capture.utcoffset() is None):
            freshness_error = "Fixture/odds snapshot timestamp is timezone-naive."
        else:
            freshness_error = "Fixture/odds snapshot timestamp is missing or invalid."
    elif snapshot_age_seconds < -60:
        freshness_error = "Fixture/odds snapshot timestamp is in the future."
    elif snapshot_age_seconds > 900:
        freshness_error = "Fixture/odds snapshot is more than 15 minutes old."
    else:
        freshness_error = None
    if freshness_error:
        return {
            "source": snapshot.get("source"), "captured_at": snapshot.get("captured_at"),
            "fixture_count": snapshot.get("fixture_count"), "source_error": snapshot.get("feed_error"),
            "minimum_odds": MIN_ODDS, "maximum_odds": MAX_ODDS,
            "approval_minimum_odds": APPROVAL_MIN_ODDS,
            "approval_maximum_odds": APPROVAL_MAX_ODDS,
            "selection_limit": SELECTION_LIMIT, "approved_selection_count": 0,
            "qualified_before_limit_count": 0, "approved_selections": [],
            "research_only_count": 0, "research_only": [],
            "blocked_value_or_price_count": 0, "blocked_value_or_price": [],
            "selection_strategy": "Full fixture set; chronological UTC kickoff order",
            "freshness_error": freshness_error,
            "snapshot_age_seconds": snapshot_age_seconds,
            "booking_code": None, "booking_status": f"Not requested; {freshness_error}",
            "la_liga_cards_source_rights_verified": la_liga_cards_rights_ok,
            "rights_blocked_count": 0, "rights_blocked_markets": [],
        }
    for fixture in snapshot.get("fixtures", []):
        kickoff_at = _kickoff_time(fixture)
        if (not fixture.get("event_id") or kickoff_at is None or kickoff_at < captured_at
                or kickoff_at > captured_at + timedelta(hours=168)
                or fixture.get("sport_id") != "sr:sport:1"):
            continue
        for market in fixture.get("markets", []):
            feature = market_feature(market.get("name", ""))
            if not feature:
                continue
            line = market_line(market.get("specifier"))
            if line is None:
                continue
            line_key = str(line).replace(".", "_")
            model_key = f"{feature}_over_{line_key}"
            try:
                prediction = model.predict(
                    fixture.get("league", ""),
                    fixture.get("home", ""),
                    fixture.get("away", ""),
                    country=fixture.get("country"),
                )
            except (ValueError, KeyError):
                continue
            gate = prediction.get("market_gates", {}).get(model_key)
            if feature == "cards" and prediction.get("competition") == "ESP_1_la-liga" and not la_liga_cards_rights_ok:
                for outcome in market.get("outcomes", []):
                    if outcome.get("active"):
                        rights_blocked.append({
                            "event_id": fixture.get("event_id"),
                            "market_id": market.get("market_id"),
                            "market_name": market.get("name"),
                            "outcome_id": outcome.get("outcome_id"),
                            "selection": outcome.get("name"),
                            "competition": prediction.get("competition"),
                            "blocked_reason": "La Liga card-label source rights are not verified for ML training and derived-model deployment.",
                        })
                continue
            for outcome in market.get("outcomes", []):
                if not outcome.get("active"):
                    continue
                label = str(outcome.get("name", ""))
                is_over = label.casefold().startswith("over")
                is_under = label.casefold().startswith("under")
                if not (is_over or is_under):
                    continue
                base_probability = prediction.get(model_key)
                if base_probability is None:
                    continue
                try:
                    probability = float(base_probability if is_over else 1.0 - base_probability)
                except (TypeError, ValueError, OverflowError):
                    continue
                if not math.isfinite(probability) or not 0.0 < probability < 1.0:
                    research.append({
                        "event_id": fixture.get("event_id"),
                        "market_id": market.get("market_id"),
                        "outcome_id": outcome.get("outcome_id"),
                        "selection": label,
                        "blocked_reason": "Independent model probability is missing, non-finite, or outside (0, 1).",
                    })
                    continue
                try:
                    odds = float(outcome.get("odds", 0))
                except (TypeError, ValueError, OverflowError):
                    odds = float("nan")
                row = {
                    "sport_id": fixture.get("sport_id"),
                    "event_id": fixture["event_id"],
                    "home_team": fixture.get("home"),
                    "away_team": fixture.get("away"),
                    "competition": fixture.get("league"),
                    "kickoff": fixture.get("kickoff"),
                    "kickoff_ms": int(fixture["kickoff_ms"]),
                    "kickoff_utc": kickoff_at.isoformat(),
                    "market_id": market.get("market_id"),
                    "market_name": market.get("name"),
                    "specifier": market.get("specifier"),
                    "outcome_id": outcome.get("outcome_id"),
                    "selection": label,
                    "odds": odds,
                    "model_probability": round(probability, 6),
                    "model_market_key": model_key,
                    "model_validation": gate if isinstance(gate, dict) else None,
                    "expected_value": round(probability * odds - 1, 6),
                }
                if not isinstance(gate, dict) or gate.get("passed") is not True:
                    row["blocked_reason"] = "Market-specific out-of-sample validation gate has not passed."
                    research.append(row)
                    continue
                if not math.isfinite(odds) or odds <= 1.0:
                    row["blocked_reason"] = "Live decimal odds are missing, non-finite, or invalid."
                    blocked.append(row)
                    continue
                if not row["event_id"] or not row["market_id"] or not row["outcome_id"]:
                    row["blocked_reason"] = "Exact event, market, and outcome identifiers are required."
                    blocked.append(row)
                    continue
                if odds < MIN_ODDS or odds > MAX_ODDS:
                    row["blocked_reason"] = (
                        f"Live odds must be between {MIN_ODDS:.2f} and {MAX_ODDS:.2f}."
                    )
                    blocked.append(row)
                    continue
                if odds < APPROVAL_MIN_ODDS or odds > APPROVAL_MAX_ODDS:
                    row["blocked_reason"] = (
                        f"Share-code approval odds must be between "
                        f"{APPROVAL_MIN_ODDS:.2f} and {APPROVAL_MAX_ODDS:.2f}."
                    )
                    blocked.append(row)
                    continue
                if probability * odds <= 1:
                    row["blocked_reason"] = "No positive expected value at the current live price."
                    blocked.append(row)
                    continue
                approved.append({
                    **row,
                    "market_id": str(row["market_id"]),
                    "outcome_id": str(row["outcome_id"]),
                    "model_market_key": model_key,
                    "model_validation": gate,
                    "validation_status": "validation_passed",
                })
    qualified_before_limit = len(approved)
    approved.sort(key=lambda row: (
        row["kickoff_ms"], row["event_id"], row["market_id"], row["outcome_id"]
    ))
    approved = approved[:SELECTION_LIMIT]
    return {
        "source": snapshot.get("source"),
        "captured_at": snapshot.get("captured_at"),
        "fixture_count": snapshot.get("fixture_count"),
        "source_error": snapshot.get("feed_error"),
        "freshness_error": None,
        "snapshot_age_seconds": snapshot_age_seconds,
        "minimum_odds": MIN_ODDS,
        "maximum_odds": MAX_ODDS,
        "approval_minimum_odds": APPROVAL_MIN_ODDS,
        "approval_maximum_odds": APPROVAL_MAX_ODDS,
        "selection_limit": SELECTION_LIMIT,
        "qualified_before_limit_count": qualified_before_limit,
        "selection_strategy": "Full fixture set; chronological UTC kickoff order",
        "approved_selection_count": len(approved),
        "approved_selections": approved,
        "research_only_count": len(research),
        "research_only": research,
        "blocked_value_or_price_count": len(blocked),
        "blocked_value_or_price": blocked,
        "la_liga_cards_source_rights_verified": la_liga_cards_rights_ok,
        "rights_blocked_count": len(rights_blocked),
        "rights_blocked_markets": rights_blocked,
        "booking_code": None,
        "booking_status": "Not requested by scanner. Only request a code after approved selections exist.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="data/independent-event-model.json.gz.b64")
    parser.add_argument("--output", default="data/non-result-market-scan.json")
    parser.add_argument("--approved-output", default="data/model-approved-selections.json")
    parser.add_argument("--snapshot", help="Use an existing captured fixture snapshot instead of making a second live request.")
    parser.add_argument("--la-liga-cards-source-registry", default="docs/la-liga-cards-source-registry.json")
    parser.add_argument("--hours", type=int, default=168)
    parser.add_argument("--pages", type=int, default=100)
    args = parser.parse_args()
    model_path = Path(args.model)
    if not model_path.is_file():
        raise SystemExit(f"Model artifact not found: {model_path}")
    model = IndependentEventModel.from_dict(load_model_artifact(model_path))
    if args.snapshot:
        snapshot_path = Path(args.snapshot)
        if not snapshot_path.is_file():
            raise SystemExit(f"Fixture snapshot not found: {snapshot_path}")
        try:
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Fixture snapshot is unreadable: {exc}")
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("fixtures"), list):
            raise SystemExit("Fixture snapshot must contain a fixtures array.")
    else:
        try:
            snapshot = SportyBetClient().get_fixtures(args.hours, args.pages)
        except SportyBetError as exc:
            raise SystemExit(f"SportyBet feed unavailable ({exc.code}): {exc}")
    registry_path = Path(args.la_liga_cards_source_registry)
    try:
        source_registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        source_registry = None  # Fail closed: no La Liga cards until the registry is readable.
    report = scan(snapshot, model, source_registry)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    approved_path = Path(args.approved_output)
    approved_path.parent.mkdir(parents=True, exist_ok=True)
    approved_path.write_text(json.dumps({"selections": report["approved_selections"]}, indent=2), encoding="utf-8")
    print(json.dumps({
        "report": str(output),
        "approved_selection_count": report["approved_selection_count"],
        "research_only_count": report["research_only_count"],
        "blocked_value_or_price_count": report["blocked_value_or_price_count"],
        "rights_blocked_count": report.get("rights_blocked_count", 0),
        "la_liga_cards_source_rights_verified": report.get("la_liga_cards_source_rights_verified", False),
        "approved_file": str(approved_path),
        "booking_code_created": False,
    }, indent=2))


if __name__ == "__main__":
    main()
