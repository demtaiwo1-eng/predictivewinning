"""Refresh upcoming fixtures from ESPN and generate honest model research estimates."""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from predictivewinning.espn_fixtures import ESPNFixtureClient, FixtureFeedError, predict_fixture_markets
from predictivewinning.independent_event_model import IndependentEventModel, load_model_artifact

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="data/independent-event-model.json.gz.b64")
    parser.add_argument("--output", default="data/fixture-predictions.json")
    parser.add_argument("--days", type=int, default=14)
    args = parser.parse_args()
    snapshot = ESPNFixtureClient().get_fixtures(days=args.days)
    model_path = Path(args.model)
    if not model_path.is_file():
        raise SystemExit(f"Independent event model artifact missing: {model_path}")
    model = IndependentEventModel.from_dict(load_model_artifact(model_path))
    predictions = predict_fixture_markets(snapshot, model)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": snapshot["source"],
        "source_url": snapshot["source_url"],
        "league_catalogue_url": snapshot.get("league_catalogue_url"),
        "league_catalogue_source": snapshot.get("league_catalogue_source"),
        "league_count": snapshot.get("league_count", 0),
        "league_coverage": snapshot.get("league_coverage", []),
        "captured_at": snapshot["captured_at"],
        "fixture_count": snapshot["fixture_count"],
        "fixtures": snapshot["fixtures"],
        "prediction_count": len(predictions),
        "status_counts": {
            "validation_passed": sum(x["validation_status"] == "validation_passed" for x in predictions),
            "validation_pending": sum(x["validation_status"] != "validation_passed" for x in predictions),
        },
        "predictions": predictions,
        "market_data_available": False,
        "booking": {"booking_code": None, "status": "No bookmaker market feed or share code is available.", "attempted": False, "wager_placed": False},
        "fixture_errors": snapshot.get("fixture_errors", []),
        "validation_policy": {"thresholds_changed": False, "failed_predictions_hidden": False, "unvalidated_predictions_are_bets": False},
    }
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"status":"fixture_prediction_feed_published","fixtures":report["fixture_count"],
                      "predictions":report["prediction_count"],"validated":report["status_counts"]["validation_passed"],
                      "booking_code_created":False,"output":str(target)}, indent=2))
if __name__ == "__main__":
    main()
