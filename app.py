from flask import Flask, jsonify, render_template, request
from predictivewinning.model import market_probabilities, implied_probability, expected_value, accumulator_odds, independent_accumulator_probability
from predictivewinning.audit import record_prediction, read_predictions\nfrom scripts.build_kickoff_slips import build_report

app = Flask(__name__)

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/health")
def health():
    return jsonify(ok=True, service="PredictiveWinning")

@app.post("/api/analyse")
def analyse():
    body = request.get_json(silent=True) or {}
    try:
        home = str(body["home_team"]).strip()
        away = str(body["away_team"]).strip()
        hxg, axg = float(body["home_xg"]), float(body["away_xg"])
        if not home or not away or home == away:
            raise ValueError("Enter two different team names")
        markets = market_probabilities(hxg, axg)
        result = {"home_team": home, "away_team": away, "home_xg": hxg, "away_xg": axg, "markets": markets}
        record_prediction(result)
        return jsonify(result)
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

@app.post("/api/odds")
def odds():
    body = request.get_json(silent=True) or {}
    try:
        legs = body["legs"]
        prices = [float(x["odds"]) for x in legs]
        probs = [float(x["probability"]) for x in legs]
        combined = accumulator_odds(prices)
        baseline = independent_accumulator_probability(probs)
        return jsonify(combined_odds=combined, independent_probability_baseline=baseline,
                       warning="This probability assumes independent selections and may be wrong when legs are correlated.")
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

@app.post("/api/kickoff-shortlists")\ndef kickoff_shortlists():\n    body = request.get_json(silent=True) or {}\n    try:\n        from datetime import datetime\n        snapshot = body["snapshot"]\n        now_value = body.get("now")\n        now = datetime.fromisoformat(now_value) if now_value else datetime.now().astimezone()\n        if now.tzinfo is None:\n            raise ValueError("now must include a timezone offset")\n        return jsonify(build_report(snapshot, now))\n    except (KeyError, TypeError, ValueError) as exc:\n        return jsonify(error=str(exc)), 400\n\n@app.get("/api/history")
def history():
    return jsonify(predictions=read_predictions())

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
