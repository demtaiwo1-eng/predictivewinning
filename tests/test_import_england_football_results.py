import csv, hashlib
from datetime import date
import pytest
from scripts.import_england_football_results import import_rows

def _source(tmp_path):
    path = tmp_path / "League_Results.csv"
    fields = ["Date","Season","HomeTeam","AwayTeam","hGoal","aGoal","Division","Tier","Expunged"]
    rows = [
        ["2025-08-02","2025/2026","Team A","Team B","2","1","League One","3","0"],
        ["2025-08-03","2025/2026","Team C","Team D","1","1","League One","3","0"],
        ["2026-08-01","2026/2027","Team E","Team F","3","0","League One","3","0"],
        ["2025-08-04","2025/2026","Team G","Team H","","","League One","3","0"],
        ["2025-08-05","2025/2026","Team I","Team J","3","0","League One","3","1"],
        ["2025-08-06","2025/2026","Team K","Team L","1","0","League Two","4","0"],
    ]
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer=csv.writer(stream); writer.writerow(fields); writer.writerows(rows)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()

def test_import_is_pinned_scoped_provenanced_and_excludes_expunged(tmp_path):
    source,digest=_source(tmp_path)
    rows,rejected=import_rows(source,commit="a"*40,expected_sha256=digest,
        permission_reference="owner-held-written-grant-2026-12-08",today=date(2026,12,8))
    assert len(rows)==2
    assert all(r["source_id"]=="seanelvidge/England-football-results" for r in rows)
    assert all(r["source_commit_sha"]=="a"*40 for r in rows)
    assert all(r["source_archive_sha256"]==digest for r in rows)
    assert all(r["source_license"]=="CC-BY-4.0+maintainer-written-permission" for r in rows)
    assert all(r["source_expunged"]=="0" for r in rows)
    assert rejected["wrong_season_or_division"]==2
    assert rejected["missing_or_invalid_score"]==1
    assert rejected["expunged"]==1

def test_import_rejects_bad_commit_and_checksum(tmp_path):
    source,digest=_source(tmp_path)
    with pytest.raises(ValueError,match="immutable"):
        import_rows(source,commit="main",expected_sha256=digest,permission_reference="grant")
    with pytest.raises(ValueError,match="checksum"):
        import_rows(source,commit="a"*40,expected_sha256="0"*64,permission_reference="grant")

def test_import_requires_permission_reference(tmp_path):
    source,digest=_source(tmp_path)
    with pytest.raises(ValueError,match="permission"):
        import_rows(source,commit="a"*40,expected_sha256=digest,permission_reference=" ")

def test_import_accepts_common_season_and_division_aliases(tmp_path):
    source, digest = _source(tmp_path)
    content = source.read_text(encoding="utf-8")
    content = content.replace("2025/2026", "2025/26").replace("League One", "EFL League One")
    source.write_text(content, encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    rows, _ = import_rows(source, commit="b" * 40, expected_sha256=digest,
        permission_reference="owner-held-written-grant-2026-12-08", today=date(2026, 12, 8))
    assert len(rows) == 2
