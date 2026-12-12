from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify, render_template, request

from predictivewinning.model import (
    market_probabilities, accumulator_odds, independent_accumulator_probability,
)
from predictivewinning.markets import market_catalog
from predictivewinning.audit import record_prediction, read_predictions, read_odds_snapshots, audit_storage_mode, AuditStoreError
from scripts.build_kickoff_slips import build_report
import json
import os
from pathlib import Path
from predictivewinning.historical_model import HistoricalTeamModel, predict_upcoming
from predictivewinning.independent_event_model import IndependentEventModel, load_model_artifact
from predictivewinning.jackpot_1x2 import predict_1x2

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/dashboard")
def dashboard():
    return render_template("dashboard.html")


@app.get("/health")
def health():
    return jsonify(ok=True, service="PredictiveWinning")


def _audit_storage_misconfigured():
    try:
        audit_storage_mode()
        return False
    except AuditStoreError:
        return True


@app.get("/api/status")
def status():
    historical_path = Path(os.getenv("HISTORICAL_MODEL_PATH", "data/historical-team-model.json"))
    event_path = Path(os.getenv("INDEPENDENT_EVENT_MODEL_PATH", "data/independent-event-model.json.gz.b64"))
    eligible = []
    event_model_available = event_path.is_file()
    if event_model_available:
        try:
            model = IndependentEventModel.from_dict(load_model_artifact(event_path))
            eligible = sorted(name for name, gates in model.market_gates.items()
                              if gates.get("first5_goal") is True)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            event_model_available = False
    return jsonify(
        service="PredictiveWinning",
        historical_model_available=historical_path.is_file(),
        independent_event_model_available=event_model_available,
        first5_live_eligible_competitions=eligible,
        first5_live_market_enabled=bool(eligible),
        audit_storage=("misconfigured" if _audit_storage_misconfigured() else audit_storage_mode()),
        booking_mode="manual SportyBet share-code only; no wager placement",
    )



def _jackpot_1x2_artifact():
    path = Path(os.getenv("JACKPOT_1X2_MODEL_PATH", "data/jackpot-1x2-model.json"))
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), dict):
        raise ValueError("Jackpot 12 model artifact has an invalid structure.")
    return payload



def _jackpot_fixture_feed_status():
    path = Path(os.getenv("PREDICTION_FEED_PATH", "data/predictions.json"))
    if not path.is_file():
        return {"available": False, "fresh": False, "message": "No fixture discovery snapshot is installed."}
    try:
        feed = json.loads(path.read_text(encoding="utf-8"))
        captured = datetime.fromisoformat(str(feed["captured_at"]).replace("Z", "+00:00"))
        if captured.tzinfo is None:
            raise ValueError("Fixture capture time has no timezone.")
        age_minutes = (datetime.now(timezone.utc) - captured.astimezone(timezone.utc)).total_seconds() / 60
        fresh = 0 <= age_minutes <= 24 * 60
        return {
            "available": True, "fresh": fresh,
            "captured_at": captured.isoformat(), "age_minutes": round(age_minutes, 1),
            "league_count": int(feed.get("league_count", 0)),
            "fixture_count": int(feed.get("fixture_count", len(feed.get("fixtures", [])))),
            "catalogue_source": feed.get("league_catalogue_source"),
            "source": feed.get("source"),
            "market_data_available": bool(feed.get("market_data_available", False)),
            "message": "Worldwide fixture snapshot is current." if fresh else "Fixture discovery snapshot is stale; refresh before calculating probabilities.",
        }
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return {"available": False, "fresh": False, "message": "Fixture discovery snapshot is invalid."}




def _jackpot_model_fixture_coverage(artifact):
    feed_path = Path(os.getenv("PREDICTION_FEED_PATH", "data/predictions.json"))
    alias_path = Path(os.getenv("JACKPOT_1X2_TEAM_ALIASES_PATH", "data/jackpot-team-aliases.json"))
    if not feed_path.is_file():
        return {"available": False, "validated_competition_fixture_count": 0,
                "team_history_ready_count": 0, "team_alias_count": 0}
    try:
        feed = json.loads(feed_path.read_text(encoding="utf-8"))
        alias_data = json.loads(alias_path.read_text(encoding="utf-8")) if alias_path.is_file() else {}
        aliases = alias_data.get("aliases", {})
        eligible_fixtures = ready = 0
        for fixture in feed.get("fixtures", []):
            competition = str(fixture.get("league") or "")
            entry = artifact.get("models", {}).get(competition)
            if not entry:
                continue
            eligible_fixtures += 1
            competition_aliases = aliases.get(competition, {})
            home_key = competition_aliases.get(fixture.get("home"), fixture.get("home"))
            away_key = competition_aliases.get(fixture.get("away"), fixture.get("away"))
            teams = entry.get("model", {}).get("teams", {})
            home_state, away_state = teams.get(home_key), teams.get(away_key)
            if (home_state and len(home_state.get("home_for", [])) >= 5
                    and away_state and len(away_state.get("away_for", [])) >= 5):
                ready += 1
        return {
            "available": True,
            "validated_competition_fixture_count": eligible_fixtures,
            "team_history_ready_count": ready,
            "team_alias_count": sum(len(value) for value in aliases.values() if isinstance(value, dict)),
        }
    except (OSError, TypeError, ValueError, KeyError, json.JSONDecodeError):
        return {"available": False, "validated_competition_fixture_count": 0,
                "team_history_ready_count": 0, "team_alias_count": 0}



@app.get("/api/jackpot-12/status")
def jackpot_12_status():
    """Report validated 1X2 model coverage; never infer coverage from fixture count."""
    try:
        fixture_discovery = _jackpot_fixture_feed_status()
        artifact = _jackpot_1x2_artifact()
        if artifact is None:
            return jsonify(available=False, eligible_competitions=[],
                           fixture_discovery=fixture_discovery,
                           message="No licensed and validated Jackpot 12 1X2 model artifact is installed.")
        competitions = artifact.get("competitions", {})
        eligible = sorted(artifact.get("eligible_competitions", []))
        fixture_coverage = _jackpot_model_fixture_coverage(artifact)
        return jsonify(available=True, eligible_competitions=eligible,
                       fixture_discovery=fixture_discovery,
                       fixture_coverage=fixture_coverage,
                       competition_count=len(competitions),
                       eligible_competition_count=len(eligible),
                       validation={name: competitions.get(name, {}) for name in eligible},
                       message="Only competition-specific models passing chronological calibration and holdout checks are available.")
    except (OSError, ValueError, json.JSONDecodeError):
        return jsonify(available=False, eligible_competitions=[],
                       error="Jackpot 12 model artifact is invalid or unavailable."), 503



def _reconcile_current_fixture(body, kickoff):
    """Require the submitted identity to match a recent, scheduled discovered fixture."""
    feed_path = Path(os.getenv("PREDICTION_FEED_PATH", "data/predictions.json"))
    if not feed_path.is_file():
        return None, "Current fixture discovery feed is unavailable.", 503
    try:
        feed = json.loads(feed_path.read_text(encoding="utf-8"))
        captured_at = datetime.fromisoformat(str(feed["captured_at"]).replace("Z", "+00:00"))
        if captured_at.tzinfo is None:
            raise ValueError("Fixture feed timestamp must include a timezone offset.")
        age = datetime.now(timezone.utc) - captured_at.astimezone(timezone.utc)
        if age < timedelta(seconds=0) or age > timedelta(hours=24):
            return None, "Fixture discovery feed is stale; refresh worldwide fixtures before calculating probabilities.", 409
        if feed.get("source_error"):
            return None, "Fixture discovery source reported an error; no probability can be calculated.", 409
        event_id = str(body["event_id"]).strip()
        fixture = next((item for item in feed.get("fixtures", [])
                        if str(item.get("event_id", "")).strip() == event_id), None)
        if fixture is None:
            return None, "Event ID does not match a fixture in the current discovery feed.", 409
        if str(fixture.get("status", "")).upper() not in ("STATUS_SCHEDULED", "SCHEDULED"):
            return None, "Only fixtures still marked scheduled can be evaluated pre-match.", 409
        checks = (
            ("competition", fixture.get("league", "")),
            ("home_team", fixture.get("home", "")),
            ("away_team", fixture.get("away", "")),
        )
        for key, discovered in checks:
            if str(body.get(key, "")).strip().casefold() != str(discovered).strip().casefold():
                return None, f"{key} does not match the discovered event.", 409
        discovered_kickoff = datetime.fromisoformat(str(fixture["kickoff"]).replace("Z", "+00:00"))
        if discovered_kickoff.tzinfo is None:
            raise ValueError("Discovered kickoff must include a timezone offset.")
        if kickoff.astimezone(timezone.utc) != discovered_kickoff.astimezone(timezone.utc):
            return None, "Kickoff does not match the discovered event.", 409
        fixture["feed_captured_at"] = feed["captured_at"]
        return fixture, None, 200
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None, "Current fixture discovery feed is invalid or missing required identity fields.", 503




@app.get("/api/jackpot-12/approved")
def jackpot_12_approved():
    """Expose only a fresh approval report; stale reports never retain approved status."""
    path = Path(os.getenv("JACKPOT_12_APPROVAL_REPORT_PATH", "reports/jackpot-12-approval-report.json"))
    if not path.is_file():
        return jsonify(available=False, approved_count=0, jackpot_12_ready=False,
                       approved_selections=[], jackpot_12_line=[],
                       message="No current SportyBet 1X2 approval report is available.")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(str(report["generated_at"]).replace("Z", "+00:00"))
        if generated.tzinfo is None:
            raise ValueError("Approval report timestamp has no timezone.")
        age = datetime.now(timezone.utc) - generated.astimezone(timezone.utc)
        if age < timedelta(seconds=0) or age > timedelta(minutes=15):
            return jsonify(available=False, approved_count=0, jackpot_12_ready=False,
                           approved_selections=[], jackpot_12_line=[],
                           message="Approval report is stale; rerun all current-price and EV gates.")
        selections = report.get("approved_selections", [])
        line = report.get("jackpot_12_line", [])
        selection_ids = {str(item.get("fixture_event_id") or "") for item in selections}
        line_ids = {str(item.get("fixture_event_id") or "") for item in line}
        ready = (report.get("jackpot_12_ready") is True and len(line) == 12
                 and len(selections) >= 12 and len(line_ids) == 12
                 and line_ids.issubset(selection_ids) and "" not in line_ids)
        if any(item.get("approved") is not True for item in selections + line):
            raise ValueError("Approval report contains a non-approved item in its approved list.")
        report_age = age.total_seconds()
        fixture_age = float(report.get("fixture_feed_age_seconds"))
        if fixture_age + report_age > 24 * 60 * 60:
            return jsonify(available=False, approved_count=0, jackpot_12_ready=False,
                           approved_selections=[], jackpot_12_line=[],
                           message="The underlying fixture discovery feed has aged beyond 24 hours; refresh and rescan.")
        for item in selections + line:
            item_price_age = float(item.get("price_age_seconds"))
            if item_price_age < 0 or item_price_age + report_age > 15 * 60:
                return jsonify(available=False, approved_count=0, jackpot_12_ready=False,
                               approved_selections=[], jackpot_12_line=[],
                               message="At least one provider price has aged beyond 15 minutes; refresh prices and rescan.")
        blocked_candidates = report.get("blocked_candidates", [])
        reason_counts = {}
        for item in blocked_candidates:
            reason = str(item.get("reason") or "Unspecified candidate blocker")
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        blocked_reason_summary = [
            {"reason": reason, "count": count}
            for reason, count in sorted(reason_counts.items(), key=lambda pair: (-pair[1], pair[0]))[:5]
        ]
        return jsonify(
            available=True, status=report.get("status"),
            generated_at=generated.isoformat(), age_seconds=report_age,
            approved_count=len(selections), jackpot_12_ready=ready,
            fixture_count=int(report.get("fixture_count", 0)),
            provider_event_count=int(report.get("provider_event_count", 0)),
            approved_selections=selections, jackpot_12_line=line if ready else [],
            blockers=report.get("blockers", []),
            blocked_candidate_count=len(blocked_candidates),
            blocked_reason_summary=blocked_reason_summary,
            wager_placed=False, booking_code_created=False,
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return jsonify(available=False, approved_count=0, jackpot_12_ready=False,
                       approved_selections=[], jackpot_12_line=[],
                       message="Approval report is invalid; no selections are approved."), 503


@app.post("/api/jackpot-12/probability")
def jackpot_12_probability():
    """Calculate an independent 1X2 probability for one identified future fixture."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Submit one fixture as a JSON object."), 400
    required = ("event_id", "kickoff", "competition", "home_team", "away_team")
    missing = [key for key in required if not str(body.get(key, "")).strip()]
    if missing:
        return jsonify(error="Missing fixture identity fields: " + ", ".join(missing)), 400
    try:
        kickoff = datetime.fromisoformat(str(body["kickoff"]).replace("Z", "+00:00"))
        if kickoff.tzinfo is None:
            raise ValueError("Kickoff must include a timezone offset.")
        if kickoff <= datetime.now(kickoff.tzinfo):
            raise ValueError("Only future fixtures can receive a pre-match probability.")
        if str(body["home_team"]).strip().casefold() == str(body["away_team"]).strip().casefold():
            raise ValueError("Home and away teams must be different.")
        fixture, fixture_error, fixture_status = _reconcile_current_fixture(body, kickoff)
        if fixture_error:
            return jsonify(eligible=False, event_id=str(body["event_id"]), reason=fixture_error), fixture_status
        artifact = _jackpot_1x2_artifact()
        if artifact is None:
            return jsonify(error="No licensed and validated Jackpot 12 1X2 model artifact is installed."), 503
        result = predict_1x2(artifact, str(body["competition"]).strip(),
                             str(body["home_team"]).strip(), str(body["away_team"]).strip())
        if result.get("eligible") is not True:
            return jsonify(eligible=False, event_id=body["event_id"],
                           reason=result.get("reason", "No validated model for this competition.")), 409
        return jsonify(
            eligible=True, stage="independent_probability_calculated",
            event_id=str(body["event_id"]), kickoff=kickoff.isoformat(),
            fixture_source=fixture.get("source"),
            fixture_feed_captured_at=fixture.get("feed_captured_at"),
            event_identity_reconciled=True,
            competition=result["competition"], home_team=result["home_team"],
            away_team=result["away_team"],
            home_team_model_key=result["home_team_model_key"],
            away_team_model_key=result["away_team_model_key"],
            raw_probabilities=result["raw_probabilities"],
            calibrated_probabilities=result["calibrated_probabilities"],
            model_version=result["model_version"],
            latest_label_date=result["latest_label_date"],
            validation=result["validation"],
            exact_event_market_reconciled=False, current_odds_verified=False,
            positive_expected_value_calculated=False, final_approval=False,
            next_required_stages=["exact event and 1X2 market reconciliation",
                                  "current SportyBet odds between 2.00 and 4.00",
                                  "freshness and positive expected-value checks"],
        )
    except (TypeError, ValueError, KeyError) as exc:
        return jsonify(error=str(exc)), 400
    except (OSError, json.JSONDecodeError):
        return jsonify(error="Jackpot 12 model artifact is invalid or unavailable."), 503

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
    except AuditStoreError:
        return jsonify(error="Prediction was not saved because durable audit storage is unavailable."), 503


@app.post("/api/cashout-assessment")
def cashout_assessment():
    """Assess a user-supplied current SportyBet offer; never contacts the provider or executes a cashout."""
    from predictivewinning.cashout import evaluate_cashout

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Submit the cash-out details as a JSON object."), 400
    forbidden_actions = {"execute", "accept_cashout", "place_bet", "automatic_cashout", "cashout_executed"}
    if forbidden_actions.intersection(body):
        return jsonify(error="This endpoint is assessment-only; wager and cashout actions are not supported."), 400
    try:
        result = evaluate_cashout(body)
        return jsonify(result)
    except (TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/market-catalog")
def non_result_market_catalog():
    body = request.get_json(silent=True) or {}
    try:
        rates = body["model_inputs"]
        return jsonify(markets=market_catalog(rates))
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
        return jsonify(
            combined_odds=combined,
            independent_probability_baseline=baseline,
            warning="This probability assumes independent selections and may be wrong when legs are correlated.",
        )
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/kickoff-shortlists")
def kickoff_shortlists():
    body = request.get_json(silent=True) or {}
    try:
        snapshot = body["snapshot"]
        now_value = body.get("now")
        now = datetime.fromisoformat(now_value) if now_value else datetime.now().astimezone()
        if now.tzinfo is None:
            raise ValueError("now must include a timezone offset")
        return jsonify(build_report(snapshot, now))
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400


@app.get("/api/predictions")
def live_prediction_feed():
    """Read the latest CI-generated research feed; never triggers betting actions."""
    feed_path = Path(os.getenv("PREDICTION_FEED_PATH", "data/predictions.json"))
    if not feed_path.is_file():
        return jsonify(available=False, prediction_count=0, predictions=[],
                       message="No live prediction feed has been generated yet.")
    try:
        payload = json.loads(feed_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("predictions"), list):
            raise ValueError("Prediction feed has an invalid structure.")
        return jsonify(available=True, **payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        app.logger.warning("Live prediction feed unavailable: %s", exc)
        return jsonify(available=False, prediction_count=0, predictions=[],
                       error="The latest prediction feed is temporarily unavailable."), 503


@app.get("/api/community-code-hub")
def community_code_hub():
    """Serve the latest public Code Hub observation as research-only context."""
    feed_path = Path(os.getenv("SPORTYBET_CODE_HUB_PATH", "data/sportybet-code-hub.json"))
    if not feed_path.is_file():
        return jsonify(available=False, card_count=0, cards=[],
                       message="No public Code Hub observation has been captured yet.")
    try:
        payload = json.loads(feed_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("cards"), list):
            raise ValueError("Code Hub observation has an invalid structure.")
        return jsonify(available=True, **payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        app.logger.warning("Public Code Hub feed unavailable: %s", exc)
        return jsonify(available=False, card_count=0, cards=[],
                       error="The public Code Hub observation is temporarily unavailable."), 503


@app.get("/api/history")
def history():
    try:
        return jsonify(predictions=read_predictions())
    except AuditStoreError as exc:
        app.logger.warning("Prediction history read failed: %s", exc)
        return jsonify(error="Prediction history is temporarily unavailable.",
                       diagnostic="Check Render application logs for the Supabase HTTP status; credentials are never returned here."), 503



@app.get("/api/odds-history")
def odds_history():
    """Return metadata for the most recent durable bookmaker odds snapshots."""
    try:
        snapshots = read_odds_snapshots(100)
        return jsonify(
            available=True,
            snapshot_count=len(snapshots),
            window="latest_100_archived_snapshots",
            snapshots=[{
                "captured_at": row.get("captured_at"),
                "recorded_at": row.get("recorded_at"),
                "snapshot_sha256": row.get("snapshot_sha256"),
                "fixture_count": row.get("fixture_count", 0),
                "market_count": row.get("market_count", 0),
                "active_outcome_count": row.get("active_outcome_count", 0),
                "priced_active_outcome_count": row.get("priced_active_outcome_count", 0),
                "settlement_status": row.get("settlement_status", "unsettled"),
            } for row in snapshots],
            settlement_labels_linked=False,
            message="Odds snapshots are archived; verified result settlement and historical model eligibility remain separate gates.",
        )
    except AuditStoreError:
        return jsonify(
            available=False, snapshot_count=0, snapshots=[],
            error="Durable odds history is unavailable. Check server-side Supabase configuration.",
        ), 503


@app.post("/api/historical-model/predict")
def historical_model_predict():
    body = request.get_json(silent=True) or {}
    try:
        home, away = str(body["home_team"]).strip(), str(body["away_team"]).strip()
        if not home or not away or home.casefold() == away.casefold():
            raise ValueError("Enter two different team names")
        artifact = Path(os.getenv("HISTORICAL_MODEL_PATH", "data/historical-team-model.json"))
        if not artifact.is_file():
            return jsonify(error="Historical model is not trained. Import licensed historical results and train it first."), 503
        model = HistoricalTeamModel.from_dict(json.loads(artifact.read_text(encoding="utf-8")))
        return jsonify(predict_upcoming(model, home, away))
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError) as exc:
        return jsonify(error=str(exc)), 400


@app.post("/api/independent-event-model/predict")
def independent_event_model_predict():
    body = request.get_json(silent=True) or {}
    try:
        competition = str(body["competition"]).strip()
        home, away = str(body["home_team"]).strip(), str(body["away_team"]).strip()
        if not competition or not home or not away or home.casefold() == away.casefold():
            raise ValueError("Enter a competition and two different team names")
        artifact = Path(os.getenv("INDEPENDENT_EVENT_MODEL_PATH", "data/independent-event-model.json.gz.b64"))
        if not artifact.is_file():
            return jsonify(error="Independent event model is not trained from licensed historical statistics."), 503
        model = IndependentEventModel.from_dict(load_model_artifact(artifact))
        prediction = model.predict(competition, home, away)
        return jsonify(competition=competition, home_team=home, away_team=away,
                       model_inputs=prediction, calibration_status="market-specific calibration where available")
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError) as exc:
        return jsonify(error=str(exc)), 400


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(error="Request body exceeds the 5 MB limit."), 413


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"),
            port=int(os.getenv("PORT", "5000")), debug=False)
