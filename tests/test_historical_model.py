from datetime import datetime, timedelta
import pytest
from predictivewinning.historical_model import HistoricalTeamModel, SigmoidCalibrator, train_evaluate, load_matches

def rows(n=300):
    start=datetime(2020,1,1)
    data=[]
    for i in range(n):
        home="Alpha" if i%2==0 else "Beta"
        away="Beta" if home=="Alpha" else "Alpha"
        hg=(i*7)%4
        ag=(i*11)%3
        data.append({"date":start+timedelta(days=i),"home_team":home,"away_team":away,
            "home_goals":hg,"away_goals":ag,"home_corners":None,"away_corners":None,
            "home_cards":None,"away_cards":None})
    return data

def test_prediction_uses_only_prior_history():
    model=HistoricalTeamModel()
    before=model.predict("Alpha","Beta")
    assert before["home_xg"]>0 and before["away_xg"]>0
    model.update(rows(1)[0])
    after=model.predict("Alpha","Beta")
    assert model.history_count==1
    assert after["team_sample"]["home"]==1

def test_calibrator_returns_valid_probability():
    c=SigmoidCalibrator().fit([.2,.3,.4,.5,.6,.7]*10,[0,0,0,1,1,1]*10)
    assert 0<c.predict(.45)<1

def test_chronological_backtest_reports_separate_splits_and_metrics():
    report=train_evaluate(rows(300))
    assert report["sample"]["train"]==180
    assert report["sample"]["calibration"]==60
    assert report["sample"]["test"]==60
    assert "over_2_5" in report["metrics"]
    for metric in report["metrics"].values():
        assert metric["raw"]["matches"]==60
        assert metric["calibrated"]["matches"]==60
        assert 0<=metric["calibrated"]["brier_score"]<=1

def test_requires_sufficient_data():
    with pytest.raises(ValueError,match="200"):
        train_evaluate(rows(100))

def test_csv_loader_requires_explicit_schema(tmp_path):
    p=tmp_path/"bad.csv"
    p.write_text("Date,HomeTeam,AwayTeam,FTHG,FTAG\\n01/01/24,A,B,1,0\\n",encoding="utf-8")
    with pytest.raises(ValueError,match="missing columns"):
        load_matches(p)


def test_model_artifact_round_trip_preserves_prediction():
    original=HistoricalTeamModel()
    for row in rows(80): original.update(row)
    original.fit_calibration(
        [original.predict("Alpha","Beta")["raw_probabilities"] for _ in range(30)],
        [{"home_goals":2,"away_goals":1} for _ in range(30)]
    )
    restored=HistoricalTeamModel.from_dict(original.to_dict())
    a=original.predict("Alpha","Beta")
    b=restored.predict("Alpha","Beta")
    assert a["home_xg"]==pytest.approx(b["home_xg"])
    assert original.calibrated(a)==pytest.approx(restored.calibrated(b))
