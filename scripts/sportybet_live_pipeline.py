"""Remote live-feed and validated non-staking SportyBet share-code pipeline."""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from predictivewinning.sportybet import SportyBetClient, SportyBetError, validate_and_book
from predictivewinning.sportybet_sports import discover_sports
from predictivewinning.audit import record_odds_snapshot, AuditStoreError
from predictivewinning.open_matchday_fixtures import fetch_fixtures

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default="data/sportybet-live-snapshot.json")
    parser.add_argument("--hours", type=int, default=168, help="Upcoming fixture window in hours (12–720).")
    parser.add_argument("--pages", type=int, default=100, help="Maximum fixture pages to request (1–100).")
    parser.add_argument("--page-size", type=int, default=50, help="Events per provider page; reduced from 100 to lower upstream gateway load.")
    parser.add_argument("--selections",help="JSON with independently model-approved exact selection IDs")
    parser.add_argument("--book",action="store_true",help="Create a non-staking SportyBet share code after fresh validation")
    args=parser.parse_args()
    client=SportyBetClient()
    try:
        snapshot=client.get_fixtures(timeline_hours=args.hours, max_pages=args.pages, page_size=args.page_size)
        # Discover provider-issued sport IDs alongside the football feed. This is
        # catalogue discovery only: no cross-sport selection is approved until
        # that sport has its own labels, market taxonomy and validation gate.
        snapshot["sport_catalogue"] = discover_sports(client)
        Path(args.output).parent.mkdir(parents=True,exist_ok=True)
        Path(args.output).write_text(json.dumps(snapshot,indent=2),encoding="utf-8")
        try:
            odds_ledger = record_odds_snapshot(snapshot)
        except AuditStoreError as ledger_error:
            odds_ledger = {"status": "not_persisted", "reason": str(ledger_error)}
            if os.getenv("ODDS_LEDGER_REQUIRED", "").strip().lower() in {"1", "true", "yes"}:
                raise SystemExit(f"Durable odds ledger required but unavailable: {ledger_error}")
        print(json.dumps({"status":"live_feed_captured","captured_at":snapshot["captured_at"],
            "odds_ledger": odds_ledger,
            "fixtures":snapshot["fixture_count"],
            "catalogued_sports":snapshot["sport_catalogue"]["sport_count"],
            "sports_selection_ready":snapshot["sport_catalogue"]["selection_ready_count"],
            "output":args.output,"official_developer_api":False},indent=2))
        if args.book:
            if not args.selections: raise SystemExit("--book requires --selections.")
            data=json.loads(Path(args.selections).read_text(encoding="utf-8"))
            result=validate_and_book(client,data.get("selections",[]))
            print(json.dumps(result,indent=2))
            if result.get("status") != "sportybet_share_code_created": raise SystemExit(2)
    except SportyBetError as exc:
        # Use a fixture-only, non-commercial fallback for research continuity.
        # It has no bookmaker odds or market IDs and can never qualify/book a leg.
        try:
            fallback = fetch_fixtures()
            fallback["feed_error"] = {
                "code": exc.code, "message": str(exc),
                "http_status": exc.status,
                "upstream_code": exc.upstream_code,
                "upstream_message": exc.upstream_message,
                "request_path": exc.request_path,
            }
            status = "fixture_fallback_no_odds"
        except Exception as fallback_error:
            # Never reuse stale fixtures or invent picks when both feeds fail.
            fallback = {
                "source": "SportyBet and fixture fallback unavailable",
                "source_url": None,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "timezone": "UTC",
                "fixtures": [],
                "fixture_count": 0,
                "market_ids_requested": [],
                "official_developer_api": False,
                "feed_error": {
                    "code": exc.code, "message": str(exc),
                    "http_status": exc.status,
                    "upstream_code": exc.upstream_code,
                    "upstream_message": exc.upstream_message,
                    "request_path": exc.request_path,
                },
                "fallback_error": str(fallback_error)[:240],
                "fallback_mode": "unavailable_no_predictions",
                "wager_placed": False,
            }
            status = "upstream_unavailable_no_predictions"
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(fallback, indent=2), encoding="utf-8")
        print(json.dumps({
            "status": status,
            "code": exc.code,
            "message": str(exc),
            "fixtures": fallback.get("fixture_count", 0),
            "fallback_mode": fallback.get("fallback_mode", "unavailable_no_predictions"),
            "odds_available": False,
            "output": args.output,
            "request_path": exc.request_path,
            "http_status": exc.status,
            "wager_placed": False,
        }, indent=2))
        return

if __name__=="__main__": main()
