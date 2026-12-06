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
