import csv
from scripts.merge_event_csv import merge, FIELDS

def write(path, rows):
    with path.open("w",newline="",encoding="utf-8") as stream:
        w=csv.DictWriter(stream,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)

def test_merge_preserves_missing_labels_and_combines_same_fixture(tmp_path):
    a=tmp_path/"a.csv"; b=tmp_path/"b.csv"
    base={"date":"2026-01-01","competition":"League X","home_team":"A","away_team":"B"}
    write(a,[{**base,"first5_goal":"1"}])
    write(b,[{**base,"home_corners":"5","away_corners":"4"}])
    rows=merge([a,b])
    assert len(rows)==1
    assert rows[0]["first5_goal"]=="1"
    assert rows[0]["home_corners"]=="5"
    assert rows[0]["home_cards"]==""

def test_merge_rejects_conflicting_duplicate_labels(tmp_path):
    a=tmp_path/"a.csv"; b=tmp_path/"b.csv"
    base={"date":"2026-01-01","competition":"League X","home_team":"A","away_team":"B"}
    write(a,[{**base,"first5_goal":"1"}])
    write(b,[{**base,"first5_goal":"0"}])
    try:
        merge([a,b])
    except ValueError as exc:
        assert "Conflicting labels" in str(exc)
    else:
        raise AssertionError("Conflicting labels must fail closed")

def test_merge_excludes_only_conflicting_field_and_reports_it(tmp_path):
    a=tmp_path/"a.csv"; b=tmp_path/"b.csv"
    base={"date":"2026-01-01","competition":"League X","home_team":"A","away_team":"B"}
    write(a,[{**base,"half_time_home_goals":"0","half_time_away_goals":"1","home_corners":"5"}])
    write(b,[{**base,"half_time_home_goals":"2","half_time_away_goals":"1","away_corners":"4"}])
    conflicts=[]
    rows=merge([a,b],conflict_policy="exclude",conflict_report=conflicts)
    assert len(rows)==1
    assert rows[0]["half_time_home_goals"]==""
    assert rows[0]["half_time_away_goals"]=="1"
    assert rows[0]["home_corners"]=="5"
    assert rows[0]["away_corners"]=="4"
    assert len(conflicts)==1
    assert conflicts[0]["field"]=="half_time_home_goals"
    assert conflicts[0]["existing_sources"]==["a.csv"]

def test_canonical_match_identity_deduplicates_case_and_whitespace_variants(tmp_path):
    a=tmp_path/"source-a.csv"; b=tmp_path/"source-b.csv"
    write(a,[{"date":"2026-01-01","competition":"League X","home_team":"Alpha FC","away_team":"Beta FC","first5_goal":"1"}])
    write(b,[{"date":"2026-01-01","competition":" league x ","home_team":"alpha fc","away_team":"BETA FC","home_corners":"5","away_corners":"4"}])
    provenance=[]
    rows=merge([a,b],provenance_report=provenance)
    assert len(rows)==1
    assert rows[0]["first5_goal"]=="1"
    assert rows[0]["home_corners"]=="5"
    assert provenance[0]["labels"]["first5_goal"]["sources"]==["source-a.csv"]
    assert provenance[0]["labels"]["home_corners"]["sources"]==["source-b.csv"]

def test_provenance_records_all_sources_for_agreeing_labels(tmp_path):
    a=tmp_path/"source-a.csv"; b=tmp_path/"source-b.csv"
    base={"date":"2026-01-01","competition":"League X","home_team":"A","away_team":"B","first5_goal":"1"}
    write(a,[base]); write(b,[base])
    provenance=[]
    merge([a,b],provenance_report=provenance)
    assert provenance[0]["labels"]["first5_goal"]["sources"]==["source-a.csv","source-b.csv"]
