"""Capture SportyBet fixtures across its discovered sports catalogue.

The public endpoint is undocumented. Non-football market ID 18 is captured only
as an unclassified research observation; this collector never approves a bet.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.sportybet import SportyBetClient
from predictivewinning.sportybet_sports import discover_sports


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def collect(client, snapshot: dict, hours: int = 168, page_size: int = 100,
            max_pages: int = 100, pause_seconds: float = 5.0,
            max_sports: int | None = None, sport_offset: int = 0) -> dict:
    """Append non-football fixture observations without making them selection-ready."""
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("fixtures"), list):
        raise ValueError("Snapshot must contain a fixtures array.")
    hours = max(12, min(int(hours), 168))
    page_size = max(20, min(int(page_size), 100))
    max_pages = max(1, min(int(max_pages), 100))
    captured = datetime.fromisoformat(str(snapshot["captured_at"]).replace("Z", "+00:00"))
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise ValueError("Snapshot captured_at must include an explicit timezone.")
    captured = captured.astimezone(timezone.utc)
    cutoff = captured + timedelta(hours=hours)

    catalogue = snapshot.get("sport_catalogue") or discover_sports(client)
    sports = catalogue.get("sports") or []
    existing = {
        str(row.get("event_id"))
        for row in snapshot["fixtures"]
        if row.get("event_id")
    }
    nonfootball = [
        sport for sport in sports
        if str(sport.get("sport_id") or "").strip()
        and str(sport.get("sport_id") or "").strip() != "sr:sport:1"
    ]
    if nonfootball:
        offset = int(sport_offset) % len(nonfootball)
        rotated = nonfootball[offset:] + nonfootball[:offset]
        selected = rotated if max_sports is None else rotated[:max(1, int(max_sports))]
    else:
        selected = []
    selected_ids = {str(sport.get("sport_id")) for sport in selected}
    observations = []
    coverage = []
    rate_limited = False
    for sport in sports:
        sport_id = str(sport.get("sport_id") or "").strip()
        sport_name = str(sport.get("name") or "").strip()
        if not sport_id or sport_id == "sr:sport:1":
            continue
        if sport_id not in selected_ids:
            coverage.append({
                "sport_id": sport_id, "sport_name": sport_name,
                "status": "deferred_rotation", "fixture_count": 0,
                "pages_fetched": 0, "market_scope": ["18"],
                "selection_ready": False, "pagination_may_be_truncated": False,
                "errors": ["Deferred to a later serialized capture run."],
            })
            continue
        if rate_limited:
            coverage.append({
                "sport_id": sport_id, "sport_name": sport_name,
                "status": "deferred_rate_limit", "fixture_count": 0,
                "pages_fetched": 0, "market_scope": ["18"],
                "selection_ready": False, "pagination_may_be_truncated": False,
                "errors": ["Capture stopped after SportyBet rate-limited an earlier request."],
            })
            continue
        sport_rows = []
        errors = []
        pages = 0
        raw_page_event_count = 0
        for page in range(1, max_pages + 1):
            query = urllib.parse.urlencode({
                "sportId": sport_id,
                # Market 18 is observed as an over/under family in the public
                # feed, but its meaning is sport-specific and remains unclassified.
                "marketId": "18",
                "pageSize": page_size,
                "pageNum": page,
                "option": 1,
                "timeline": hours,
            })
            try:
                if pause_seconds > 0:
                    time.sleep(pause_seconds)
                payload = client._request("/factsCenter/pcUpcomingEvents?" + query)
            except Exception as exc:
                message = str(exc)
                errors.append(f"{type(exc).__name__}: {message[:180]}")
                if (
                    str(getattr(exc, "upstream_code", "")) == "19411"
                    or "rate limit exceeded" in message.casefold()
                ):
                    rate_limited = True
                break
            if payload.get("bizCode") not in (None, 10000, "10000"):
                errors.append(f"Provider rejected request: bizCode={payload.get('bizCode')}")
                break
            tournaments = (payload.get("data") or {}).get("tournaments") or []
            page_events = []
            raw_page_event_count = sum(len(tournament.get("events") or []) for tournament in tournaments)
            for tournament in tournaments:
                for event in tournament.get("events") or []:
                    event_sport = event.get("sport") or {}
                    returned_sport_id = str(event_sport.get("id") or "").strip()
                    if returned_sport_id and returned_sport_id != sport_id:
                        continue
                    start_ms = _as_int(event.get("estimateStartTime"))
                    if start_ms is None:
                        continue
                    kickoff = datetime.fromtimestamp(start_ms / 1000, timezone.utc)
                    if kickoff < captured or kickoff > cutoff:
                        continue
                    event_id = str(event.get("eventId") or "").strip()
                    if not event_id or event_id in existing:
                        continue
                    markets = []
                    for market in event.get("markets") or []:
                        outcomes = []
                        for outcome in market.get("outcomes") or []:
                            try:
                                odds = float(outcome.get("odds"))
                            except (TypeError, ValueError):
                                odds = None
                            outcomes.append({
                                "outcome_id": str(outcome.get("id") or ""),
                                "name": str(outcome.get("desc") or ""),
                                "odds": odds,
                                "active": outcome.get("isActive", 1) in (1, True, "1"),
                            })
                        markets.append({
                            "market_id": str(market.get("id") or ""),
                            "name": str(market.get("desc") or market.get("name") or ""),
                            "specifier": market.get("specifier"),
                            "status": market.get("status"),
                            "market_guide": market.get("marketGuide"),
                            "source_type": market.get("sourceType"),
                            "outcomes": outcomes,
                            "classification_status": "unverified_sport_specific_taxonomy",
                            "selection_ready": False,
                        })
                    page_events.append({
                        "sport_id": sport_id,
                        "sport_name": sport_name,
                        "event_id": event_id,
                        "home": str(event.get("homeTeamName") or ""),
                        "away": str(event.get("awayTeamName") or ""),
                        "kickoff_ms": start_ms,
                        "kickoff": kickoff.isoformat(),
                        "status": str(event.get("matchStatus") or ""),
                        "league": str(tournament.get("name") or ""),
                        "country": str(tournament.get("categoryName") or ""),
                        "markets": markets,
                        "selection_ready": False,
                        "selection_block_reason": (
                            "No sport-specific historical labels, market taxonomy, "
                            "independent calibration, and chronological holdout approval."
                        ),
                        "market_capture_scope": "market_id_18_research_only",
                    })
            pages += 1
            for row in page_events:
                if row["event_id"] not in existing:
                    existing.add(row["event_id"])
                    sport_rows.append(row)
            if raw_page_event_count < page_size:
                break
        truncated = pages >= max_pages and raw_page_event_count >= page_size
        observations.extend(sport_rows)
        coverage.append({
            "sport_id": sport_id,
            "sport_name": sport_name,
            "status": "rate_limited" if rate_limited and errors else ("truncated" if truncated else ("captured" if sport_rows else ("error" if errors else "no_upcoming_fixtures"))),
            "fixture_count": len(sport_rows),
            "pages_fetched": pages,
            "market_scope": ["18"],
            "selection_ready": False,
            "pagination_may_be_truncated": truncated,
            "errors": errors,
        })

    snapshot["football_fixture_count"] = sum(
        1 for row in snapshot["fixtures"] if row.get("sport_id") == "sr:sport:1"
    )
    snapshot["multi_sport_fixture_count"] = len(observations)
    snapshot["multi_sport_coverage"] = coverage
    snapshot["fixtures"].extend(observations)
    snapshot["fixture_count"] = len(snapshot["fixtures"])
    snapshot["coverage_scope"] = (
        "Discovered SportyBet sports are rotated across serialized capture runs "
        "within the 168-hour UTC window; rate-limited requests are stopped and "
        "unqueried sports are explicitly deferred. Football uses its configured "
        "non-result market set; non-football market 18 is research-only and is "
        "not selection-ready."
    )
    snapshot["multi_sport_selection_ready_count"] = 0
    snapshot["multi_sport_rate_limited"] = rate_limited
    snapshot["wager_placed"] = False
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", default="data/sportybet-live-snapshot.json")
    parser.add_argument("--hours", type=int, default=168)
    parser.add_argument("--pages", type=int, default=100)
    parser.add_argument("--max-sports", type=int, default=1)
    parser.add_argument("--sport-offset", type=int, default=0)
    parser.add_argument("--pause-seconds", type=float, default=5.0)
    args = parser.parse_args()
    path = Path(args.snapshot)
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    result = collect(
        SportyBetClient(), snapshot, args.hours, max_pages=args.pages,
        pause_seconds=args.pause_seconds, max_sports=args.max_sports,
        sport_offset=args.sport_offset,
    )
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": "multisport_research_capture_complete",
        "football_fixture_count": result["football_fixture_count"],
        "multi_sport_fixture_count": result["multi_sport_fixture_count"],
        "total_fixture_count": result["fixture_count"],
        "sports_queried": len(result["multi_sport_coverage"]),
        "sports_with_fixtures": sum(x["fixture_count"] > 0 for x in result["multi_sport_coverage"]),
        "selection_ready_count": 0,
        "rate_limited": result["multi_sport_rate_limited"],
        "wager_placed": False,
    }, indent=2))


if __name__ == "__main__":
    main()
