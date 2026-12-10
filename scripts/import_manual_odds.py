"""Build a keyless research snapshot from odds the user is entitled to supply.

No API keys, login credentials, scraping, or provider endpoint access are used.
The importer preserves source identifiers but never declares them booking-compatible.
"""
from __future__ import annotations
import argparse
import csv
import json
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

REQUIRED = {
    "event_id", "kickoff", "home", "away", "competition", "country",
    "market_id", "specifier", "outcome_id", "market_type", "selection",
    "line", "odds", "odds_last_update",
}
MIN_SELECTION_ODDS = 2.00
MAX_SELECTION_ODDS = 4.00
ALLOWED_COMPETITIONS = {
    "ITA_2_serie-b", "AUT_1_bundesliga", "ENG_5_national-league",
    "NED_1_eredivisie", "SCO_1_premiership",
}


def _aware(value: str, field: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone offset")
    return parsed


def build_snapshot(csv_path: str | Path, captured_at: datetime | None = None) -> dict:
    captured_at = captured_at or datetime.now(timezone.utc)
    if captured_at.tzinfo is None:
        raise ValueError("captured_at must include a timezone offset")
    fixtures = OrderedDict()
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError("CSV is missing required columns: " + ", ".join(sorted(missing)))
        for line_number, row in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in row.values()):
                continue
            event_id = str(row["event_id"]).strip()
            competition = str(row["competition"]).strip()
            if not event_id:
                raise ValueError(f"line {line_number}: event_id is required")
            if competition not in ALLOWED_COMPETITIONS:
                raise ValueError(f"line {line_number}: unsupported competition {competition!r}")
            kickoff = _aware(row["kickoff"], f"line {line_number} kickoff")
            updated = _aware(row["odds_last_update"], f"line {line_number} odds_last_update")
            try:
                odds, line = float(row["odds"]), float(row["line"])
            except (TypeError, ValueError):
                raise ValueError(f"line {line_number}: odds and line must be numeric")
            if not MIN_SELECTION_ODDS <= odds <= MAX_SELECTION_ODDS:
                raise ValueError(f"line {line_number}: odds must be between {MIN_SELECTION_ODDS:.2f} and {MAX_SELECTION_ODDS:.2f}")
            if not all(str(row[key]).strip() for key in (
                "home", "away", "market_id", "specifier", "outcome_id",
                "market_type", "selection"
            )):
                raise ValueError(f"line {line_number}: fixture and market identifiers cannot be blank")
            fixture = fixtures.setdefault(event_id, {
                "id": event_id, "event_id": event_id,
                "home": str(row["home"]).strip(), "away": str(row["away"]).strip(),
                "kickoff": kickoff.isoformat(), "status": "upcoming",
                "competition": competition, "country": str(row["country"]).strip(),
                "markets": [],
            })
            if (fixture["home"] != str(row["home"]).strip()
                    or fixture["away"] != str(row["away"]).strip()
                    or fixture["kickoff"] != kickoff.isoformat()
                    or fixture["competition"] != competition):
                raise ValueError(f"line {line_number}: conflicting fixture metadata for {event_id}")
            fixture["markets"].append({
                "market_type": str(row["market_type"]).strip(),
                "selection": str(row["selection"]).strip(),
                "line": line, "odds": odds,
                "market_id": str(row["market_id"]).strip(),
                "specifier": str(row["specifier"]).strip(),
                "outcome_id": str(row["outcome_id"]).strip(),
                "source_provider": "manual-user-supplied",
                "source_bookmaker": str(row.get("source_bookmaker") or "").strip() or None,
                "source_bookmaker_id": str(row.get("source_bookmaker_id") or "").strip() or None,
                "odds_last_update": updated.isoformat(),
                "booking_compatible": False,
            })
    return {
        "source": "manually supplied odds CSV; provenance must be verified by the operator",
        "captured_at": captured_at.astimezone(timezone.utc).isoformat(),
        "fixtures": list(fixtures.values()),
        "fixture_count": len(fixtures),
        "market_count": sum(len(f["markets"]) for f in fixtures.values()),
        "odds_band": {"minimum": MIN_SELECTION_ODDS, "maximum": MAX_SELECTION_ODDS},
        "api_key_required": False,
        "external_api_called": False,
        "booking_compatible": False,
        "betting_use_authorized": False,
        "wager_placed": False,
        "limitations": [
            "The CSV must come from a source the operator is entitled to access and use.",
            "Manual data is not independently authenticated; verify prices, event IDs and timestamps.",
            "Imported provider identifiers are not automatically SportyBet identifiers.",
            "This snapshot cannot generate a SportyBet share code or submit a stake.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, help="User-supplied odds CSV")
    parser.add_argument("--output", default="data/manual-odds-snapshot.json")
    parser.add_argument("--captured-at", help="Timezone-aware ISO timestamp; defaults to now")
    args = parser.parse_args()
    captured = _aware(args.captured_at, "captured_at") if args.captured_at else None
    snapshot = build_snapshot(args.csv, captured)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "manual_keyless_snapshot_created",
        "fixtures": snapshot["fixture_count"],
        "markets": snapshot["market_count"],
        "api_key_required": False,
        "booking_compatible": False,
        "wager_placed": False,
        "output": args.output,
    }, indent=2))


if __name__ == "__main__":
    main()
