from datetime import date
import pytest
from scripts.collect_openfootball_league_one import collect

def fake_fetch(url):
    season=url.split("/")[-2]
    return {"name":f"English League One {season.replace('-', '/')}",
      "matches":[
        {"date":"2025-08-01","team1":"Home FC","team2":"Away FC","score":{"ft":[2,1],"ht":[1,0]}},
        {"date":"2025-08-02","team1":"Home FC","team2":"Away FC","score":[0,0]},
        {"date":"2025-08-03","team1":"Home FC","team2":"Away FC","score":None},
        {"date":"2025-08-04","team1":"Home FC","team2":"Away FC","score":{"ft":[1,0]}},
      ]}

def test_collector_keeps_only_published_completed_scores_and_provenance():
    rows,meta=collect(seasons=("2025-26",),today=date(2025,8,10),fetch=fake_fetch,min_records=1)
    assert len(rows)==3
    assert rows[0]["home_goals"]==2 and rows[0]["half_time_home_goals"]==1
    assert rows[1]["half_time_home_goals"]==""
    assert rows[0]["competition"]=="ENG_3_league-one"
    assert rows[0]["license"]=="CC0-1.0"
    assert meta["labels_excluded"]==["cards","corners","xG","bookmaker_odds"]
    assert meta["rejected"]["missing_final_score"]==1

def test_collector_rejects_future_matches():
    with pytest.raises(ValueError,match="completed unique matches"):
        collect(seasons=("2025-26",),today=date(2025,7,1),fetch=fake_fetch,min_records=1)

def test_duplicate_matches_are_not_counted_twice():
    rows,meta=collect(seasons=("2025-26",),today=date(2025,8,10),fetch=fake_fetch)
    assert len(rows)==3
    assert meta["rejected"]["duplicate"]==0
