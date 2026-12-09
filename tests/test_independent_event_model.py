import json
from datetime import datetime, timedelta
import pytest
from predictivewinning.independent_event_model import (
    FEATURES, IndependentEventModel, load_event_matches, load_model_artifact, write_model_artifact, train_event_model, _Calibrator
)

def sample(n=420):
    start=datetime(2024,1,1); rows=[]
    for i in range(n):
        h="Alpha" if i%2==0 else "Beta"; a="Beta" if h=="Alpha" else "Alpha"
        rows.append({"date":start+timedelta(days=i),"competition":"League A",
          "home_team":h,"away_team":a,
          "home_corners":float(3+(i*7)%8),"away_corners":float(2+(i*5)%7),
          "home_cards":float((i*3)%4),"away_cards":float((i*5)%3),
          "half_time_home_goals":float((i*7)%3),"half_time_away_goals":float((i*11)%2),
          "first5_goal":int((i*13)%7==0)})
    return rows

def test_compressed_model_artifact_round_trips_with_large_size_reduction(tmp_path):
    model = IndependentEventModel()
    for row in sample(250):
        model.update(row)
    before = model.predict("League A", "Alpha", "Beta")
    artifact = model.to_dict()
    uncompressed_size = len(json.dumps(artifact, separators=(",", ":")).encode("utf-8"))

    path = tmp_path / "independent-event-model.json.gz.b64"
    written_size = write_model_artifact(path, model)
    loaded = load_model_artifact(path)
    restored = IndependentEventModel.from_dict(loaded)
    after = restored.predict("League A", "Alpha", "Beta")

    assert written_size < uncompressed_size * 0.6
    assert loaded["history_encoding"] == "decayed_sufficient_statistics_v1"
    for key, value in before.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            assert after[key] == pytest.approx(value)


def test_independent_rates_are_not_derived_from_goal_xg():
    m=IndependentEventModel()
    for row in sample(100): m.update(row)
    pred=m.predict("League A","Alpha","Beta")
    assert "home_corners_rate" in pred and "home_cards_rate" in pred
    assert "home_first_half_goals_rate" in pred
    assert 0 < pred["first5_goal_yes"] < 1
    assert pred["first5_goal_yes"] + pred["first5_goal_no"] == pytest.approx(1.0)
    assert pred["home_corners_rate"] != pred["home_first_half_goals_rate"]

def test_competitions_are_isolated():
    m=IndependentEventModel()
    for row in sample(100):
        m.update(row)
    with pytest.raises(ValueError,match="Insufficient independent event history"):
        m.predict("League B","Alpha","Beta")

def test_chronological_backtest_and_market_metrics():
    report=train_event_model(sample())
    assert report["sample"]["total"]==420
    assert "League A" in report["competition_metrics"]
    metrics=report["competition_metrics"]["League A"]
    assert "corners_over_8_5" in metrics
    assert metrics["corners_over_8_5"]["raw"]["count"] > 0
    assert metrics["cards_over_3_5"]["calibrated"]["count"] > 0
    assert metrics["first5_goal_yes_no"]["raw"]["count"] > 0
    assert metrics["first5_goal_yes_no"]["training_base_rate_baseline"]["count"] > 0
    assert metrics["first5_goal_yes_no"]["calibration_sample_count"] >= 30
    assert metrics["first5_goal_yes_no"]["deployment_gate"]["first5_goal"] is False
    assert metrics["corners_over_8_5"]["deployment_gate"]["sport_id"] == "sr:sport:1"
    assert "historical data is older than 365 days" in metrics["first5_goal_yes_no"]["deployment_gate"]["reasons"]

def test_artifact_round_trip():
    m=IndependentEventModel()
    for row in sample(100): m.update(row)
    a=m.predict("League A","Alpha","Beta")
    restored=IndependentEventModel.from_dict(m.to_dict())
    b=restored.predict("League A","Alpha","Beta")
    assert a["home_corners_rate"]==pytest.approx(b["home_corners_rate"])
    assert a["first5_goal_yes"]==pytest.approx(b["first5_goal_yes"])

def test_compact_artifact_preserves_predictions_and_supports_incremental_updates():
    import json

    model = IndependentEventModel()
    rows = sample(100)
    for row in rows:
        model.update(row)
    before = model.predict("League A", "Alpha", "Beta")

    artifact = model.to_dict()
    state = artifact["competitions"]["League A"]["Alpha"]
    assert artifact["history_encoding"] == "decayed_sufficient_statistics_v1"
    assert state["home_for"]["corners"]["_compact"] is True
    assert "home_corners_rate" in before

    compact_size = len(json.dumps(artifact))
    raw_size = len(json.dumps(model.competitions))
    assert compact_size < raw_size * 0.7

    restored = IndependentEventModel.from_dict(artifact)
    after = restored.predict("League A", "Alpha", "Beta")
    for key, value in before.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            assert after[key] == pytest.approx(value)

    next_row = sample(101)[-1]
    model.update(next_row)
    restored.update(next_row)
    expected = model.predict("League A", "Alpha", "Beta")
    actual = restored.predict("League A", "Alpha", "Beta")
    for key, value in expected.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            assert actual[key] == pytest.approx(value)


def test_loader_requires_competition_and_event_labels(tmp_path):
    p=tmp_path/"bad.csv"
    p.write_text("date,home_team,away_team\n2024-01-01,A,B\n",encoding="utf-8")
    with pytest.raises(ValueError,match="Missing required columns"):
        load_event_matches(p)


def test_common_competition_alias_resolves_to_country_scoped_training_competition():
    m=IndependentEventModel()
    for row in sample(100):
        m.update(row)
    # The live league name is ambiguous without its country; resolve to the
    # canonical tiered ID only when the country context is present.
    m.competitions["ENG_1_premier-league"] = m.competitions.pop("League A")
    p=m.predict("Premier League","Alpha","Beta",country="England")
    assert p["competition"] == "ENG_1_premier-league"
    assert "first5_goal_yes" in p


def test_failed_first5_deployment_gate_withholds_betting_probability():
    m=IndependentEventModel()
    for row in sample(100):
        m.update(row)
    m.market_gates["League A"]={"first5_goal":False,"reasons":["holdout failed"]}
    prediction=m.predict("League A","Alpha","Beta")
    assert prediction["first5_market_eligible"] is False
    assert "first5_goal_research_estimate" in prediction
    assert "first5_goal_yes" not in prediction


def test_legacy_artifact_without_gate_cannot_publish_first5_market():
    m=IndependentEventModel()
    for row in sample(100):
        m.update(row)
    artifact=m.to_dict()
    artifact.pop("market_gates")
    restored=IndependentEventModel.from_dict(artifact)
    prediction=restored.predict("League A","Alpha","Beta")
    assert prediction["first5_market_eligible"] is False
    assert "first5_goal_yes" not in prediction


def test_sportybet_competition_name_matches_full_country_prefixed_id():
    m = IndependentEventModel()
    for row in sample(100):
        row["competition"] = "ITA_Serie_A"
        m.update(row)
    prediction = m.predict("Serie A", "Alpha", "Beta", country="Italy")
    assert prediction["competition"] == "ITA_Serie_A"
    assert "home_corners_rate" in prediction


def test_country_scoped_non_top_flight_competition_resolves_by_country():
    m = IndependentEventModel()
    for row in sample(120):
        row["competition"] = "ALG_ligue-1"
        m.update(row)
    prediction = m.predict("Ligue 1", "Alpha", "Beta", country="Algeria")
    assert prediction["competition"] == "ALG_ligue-1"
    assert "home_corners_rate" in prediction


def test_country_prefixed_competition_matching_normalizes_accents():
    m = IndependentEventModel()
    for row in sample(120):
        row["competition"] = "BRA_1_serie-a"
        m.update(row)
    prediction = m.predict("Brasileiro Série A", "Alpha", "Beta", country="Brazil")
    assert prediction["competition"] == "BRA_1_serie-a"


def test_country_prefixed_competition_matching_resolves_algerian_league():
    m = IndependentEventModel()
    for row in sample(120):
        row["competition"] = "ALG_ligue-1"
        m.update(row)
    prediction = m.predict("Ligue 1", "Alpha", "Beta", country="Algeria")
    assert prediction["competition"] == "ALG_ligue-1"


def test_competition_matching_keeps_ambiguous_names_blocked():
    m = IndependentEventModel()
    for row in sample(100):
        row["competition"] = "ITA_Serie_A"
        m.update(row)
    for row in sample(100):
        row["competition"] = "BRA_Serie_A"
        m.update(row)
    with pytest.raises(ValueError, match="no unambiguous historical competition match"):
        m.predict("Serie A", "Alpha", "Beta")


def test_market_freshness_uses_latest_market_label_not_latest_fixture():
    rows = sample(420)
    latest = dict(rows[-1])
    latest["date"] = datetime(2026, 12, 1)
    latest["home_corners"] = None
    latest["away_corners"] = None
    latest["home_cards"] = 2.0
    latest["away_cards"] = 1.0
    latest["half_time_home_goals"] = 1.0
    latest["half_time_away_goals"] = 0.0
    latest["first5_goal"] = 0
    rows.append(latest)

    report = train_event_model(rows)
    gates = report["competition_metrics"]["League A"]
    corner_gate = gates["corners_over_8_5"]["deployment_gate"]
    card_gate = gates["cards_over_3_5"]["deployment_gate"]
    assert "historical data is older than 365 days" in corner_gate["reasons"]
    assert corner_gate["latest_label_date"] == "2025-02-23"
    assert card_gate["latest_label_date"] == "2026-12-01"
    assert "historical data is older than 365 days" not in card_gate["reasons"]
    first5_gate = gates["first5_goal_yes_no"]["deployment_gate"]
    assert first5_gate["latest_first5_label_date"] == "2026-12-01"
    assert "historical data is older than 365 days" not in first5_gate["reasons"]


def test_country_tier_competition_id_matches_sportybet_league_name():
    m = IndependentEventModel()
    for row in sample(120):
        row["competition"] = "ENG_2_championship"
        m.update(row)
    prediction = m.predict("Championship", "Alpha", "Beta", country="England")
    assert prediction["competition"] == "ENG_2_championship"
    assert "home_corners_rate" in prediction


def test_specific_country_competition_is_preferred_over_broad_historical_alias():
    m = IndependentEventModel()
    for row in sample(120):
        row["competition"] = "ENG_1_premier-league"
        m.update(row)
    for row in sample(120):
        row["competition"] = "England"
        m.update(row)
    prediction = m.predict("Premier League", "Alpha", "Beta", country="England")
    assert prediction["competition"] == "ENG_1_premier-league"


def test_numeric_tier_prefix_is_removed_for_competition_name_matching():
    m = IndependentEventModel()
    for row in sample(120):
        row["competition"] = "GER_3_3-liga"
        m.update(row)
    prediction = m.predict("3. Liga", "Alpha", "Beta", country="Germany")
    assert prediction["competition"] == "GER_3_3-liga"



def test_platt_calibrator_newton_fit_corrects_overconfident_probabilities():
    probabilities = [0.1] * 100 + [0.9] * 100
    # Deliberately less extreme observed frequencies than the raw model claims.
    labels = [1] * 30 + [0] * 70 + [1] * 70 + [0] * 30
    calibrator = _Calibrator().fit(probabilities, labels)
    calibrated = [calibrator.predict(p) for p in probabilities]

    def brier(ps):
        return sum((p-y)**2 for p, y in zip(ps, labels)) / len(labels)

    def log_loss(ps):
        import math
        return -sum(y*math.log(max(p, 1e-9)) + (1-y)*math.log(max(1-p, 1e-9))
                    for p, y in zip(ps, labels)) / len(labels)

    assert all(0 < p < 1 for p in calibrated)
    assert brier(calibrated) < brier(probabilities)
    assert log_loss(calibrated) < log_loss(probabilities)


def test_platt_calibrator_rejects_non_binary_labels_and_sparse_samples():
    with pytest.raises(ValueError, match="Calibration needs 30\\+ examples"):
        _Calibrator().fit([0.4] * 20, [0, 1] * 10)
    with pytest.raises(ValueError, match="binary labels"):
        _Calibrator().fit([0.4] * 30, [0, 1] * 14 + [2, 0])


def test_loader_rejects_fractional_event_counts_instead_of_silently_treating_them_as_counts(tmp_path):
    p=tmp_path/"fractional.csv"
    header="date,competition,home_team,away_team,home_corners,away_corners,home_cards,away_cards,half_time_home_goals,half_time_away_goals,first5_goal\n"
    rows=[]
    for i in range(200):
        rows.append(f"2024-01-{(i%28)+1:02d},League A,A{i},B{i},5.5,4,1,0,0,0,0")
    p.write_text(header+"\n".join(rows)+"\n",encoding="utf-8")
    with pytest.raises(ValueError,match="whole-number count"):
        load_event_matches(p)


def test_loader_rejects_non_binary_first5_labels_without_integer_truncation(tmp_path):
    p=tmp_path/"bad-first5.csv"
    header="date,competition,home_team,away_team,first5_goal\n"
    rows=[f"2024-01-{(i%28)+1:02d},League A,A{i},B{i},0" for i in range(199)]
    rows.append("2024-02-01,League A,Alpha,Beta,0.5")
    p.write_text(header+"\n".join(rows)+"\n",encoding="utf-8")
    with pytest.raises(ValueError,match="exactly 0 or 1"):
        load_event_matches(p)


def test_loader_rejects_duplicate_match_rows_even_when_team_case_differs(tmp_path):
    p=tmp_path/"duplicates.csv"
    header="date,competition,home_team,away_team,first5_goal\n"
    rows=[f"2024-01-{(i%28)+1:02d},League A,A{i},B{i},0" for i in range(199)]
    rows.append("2024-01-01, league a , a0 , b0 ,0")
    p.write_text(header+"\n".join(rows)+"\n",encoding="utf-8")
    with pytest.raises(ValueError,match="Duplicate match identity"):
        load_event_matches(p)

def test_loader_quarantines_future_dated_rows_and_preserves_audit(tmp_path):
    from datetime import date, datetime, timedelta
    p = tmp_path / "future.csv"
    quarantine = tmp_path / "quarantine.json"
    historical = [
        f"{(date(2024, 1, 1) + timedelta(days=i)).isoformat()},League A,Home{i},Away{i},5,4"
        for i in range(200)
    ]
    future = (datetime.now().date() + timedelta(days=2)).isoformat()
    historical.append(f"{future},League A,FutureHome,FutureAway,5,4")
    p.write_text(
        "date,competition,home_team,away_team,home_corners,away_corners\n"
        + "\n".join(historical) + "\n",
        encoding="utf-8",
    )
    rows = load_event_matches(p, quarantine_path=quarantine)
    audit = json.loads(quarantine.read_text(encoding="utf-8"))
    assert len(rows) == 200
    assert audit["quarantined_row_count"] == 1
    assert audit["rows"][0]["date"] == future
    assert audit["rows"][0]["reason"] == "Future-dated fixture is not an observed historical result."

