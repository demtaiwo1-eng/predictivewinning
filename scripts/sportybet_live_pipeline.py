"""Remote live-feed and validated non-staking SportyBet share-code pipeline."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from predictivewinning.sportybet import SportyBetClient, SportyBetError, validate_and_book

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default="data/sportybet-live-snapshot.json")
    parser.add_argument("--selections",help="JSON with independently model-approved exact selection IDs")
    parser.add_argument("--book",action="store_true",help="Create a non-staking SportyBet share code after fresh validation")
    args=parser.parse_args()
    client=SportyBetClient()
    try:
        snapshot=client.get_fixtures()
        Path(args.output).parent.mkdir(parents=True,exist_ok=True)
        Path(args.output).write_text(json.dumps(snapshot,indent=2),encoding="utf-8")
        print(json.dumps({"status":"live_feed_captured","captured_at":snapshot["captured_at"],
            "fixtures":snapshot["fixture_count"],"output":args.output,"official_developer_api":False},indent=2))
        if args.book:
            if not args.selections: raise SystemExit("--book requires --selections.")
            data=json.loads(Path(args.selections).read_text(encoding="utf-8"))
            result=validate_and_book(client,data.get("selections",[]))
            print(json.dumps(result,indent=2))
            if result.get("status") != "sportybet_share_code_created": raise SystemExit(2)
    except SportyBetError as exc:
        print(json.dumps({"status":"upstream_error","code":exc.code,"message":str(exc),"wager_placed":False},indent=2))
        raise SystemExit(1)

if __name__=="__main__": main()
