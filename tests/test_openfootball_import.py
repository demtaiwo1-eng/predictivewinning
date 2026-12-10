import csv
import json
from pathlib import Path

from scripts.import_openfootball_cc0 import FIELDS, canonical_competition, import_tree, parse_dataset


def test_country_prefixed_competitions_share_stable_ids_across_seasons():
    assert canonical_competition("Algeria | Ligue 1 2024/25") == "ALG_ligue-1"
    assert canonical_competition("Albania Super League 2023/24") == "ALB_super-league"
    assert canonical_competition("England | Premier League 2025/26") == "ENG_1_premier-league"
    assert canonical_competition("Copa Sudamericana 2025") == "CONMEBOL_2_copa-sudamericana"
    assert canonical_competition("Copa Libertadores 2025") == "CONMEBOL_1_copa-libertadores"
    assert canonical_competition("Brasileiro Série B 2024/25") == "BRA_2_serie-b"
    assert canonical_competition("Hungarian Cup 2024/25") == "HUN_cup"
    assert canonical_competition("English National League 2024/25") == "ENG_5_national-league"


def test_imports_only_observed_full_time_and_half_time_scores(tmp_path: Path):
    data = {
        "name": "Premier League 2025/26",
        "matches": [
            {"date": "2025-08-01", "team1": "Alpha", "team2": "Beta",
             "score": {"ft": [2, 1], "ht": [1, 0]}},
            {"date": "2025-08-08", "team1": "Gamma", "team2": "Delta",
             "score": {"ft": [0, 0]}},
        ],
    }
    path = tmp_path / "league.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    rows = parse_dataset(path)
    assert len(rows) == 2
    assert rows[0]["home_goals"] == 2
    assert rows[0]["half_time_home_goals"] == 1
    assert rows[1]["half_time_home_goals"] == ""
    assert rows[0]["home_corners"] == ""
    assert rows[0]["home_cards"] == ""
    assert rows[0]["first5_goal"] == ""
    assert rows[0]["source_license"] == "CC0-1.0"


def test_cross_source_duplicate_fixture_rows_are_preserved_for_label_merge(tmp_path: Path):
    json_dir = tmp_path / "football-json" / "england" / "2025-26"
    txt_dir = tmp_path / "england"
    json_dir.mkdir(parents=True)
    txt_dir.mkdir(parents=True, exist_ok=True)
    payload = {"name": "English Premier League 2025/26", "matches": [
        {"date": "2025-08-01", "team1": "Alpha", "team2": "Beta",
         "score": {"ht": [1, 0]}}
    ]}
    (json_dir / "premier-league.json").write_text(json.dumps(payload), encoding="utf-8")
    (txt_dir / "premier-league.txt").write_text(
        "= English Premier League 2025/26\n"
        "# Date Fri Aug 1 2025 - Fri Aug 1 2025 (0d)\n"
        "  Fri Aug 1 2025\n"
        "    19:00 Alpha v Beta 2-1 (1-0)\n",
        encoding="utf-8",
    )
    rows, coverage = import_tree(tmp_path)
    assert len(rows) == 2
    assert {row["competition"] for row in rows} == {"ENG_1_premier-league"}
    assert {row["source_id"] for row in rows} == {
        "openfootball/football.json", "openfootball/england"
    }
    assert coverage["duplicate_rows_skipped"] == 0

    from scripts.merge_event_csv import FIELDS as MERGE_FIELDS, merge
    source_files = []
    for index, row in enumerate(rows):
        source_path = tmp_path / f"source-{index}.csv"
        with source_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=MERGE_FIELDS)
            writer.writeheader()
            writer.writerow({field: row.get(field, "") for field in MERGE_FIELDS})
        source_files.append(source_path)
    provenance = []
    merged = merge(source_files, provenance_report=provenance)
    assert len(merged) == 1
    assert merged[0]["half_time_home_goals"] == "1"
    assert merged[0]["half_time_away_goals"] == "0"
    assert provenance[0]["labels"]["half_time_home_goals"]["sources"] == [
        "source-0.csv", "source-1.csv"
    ]


def test_import_tree_reports_competition_and_market_coverage(tmp_path: Path):
    (tmp_path / "2025-26").mkdir()
    payload = {"name": "Serie A", "matches": [
        {"date": "2025-08-01", "team1": "A", "team2": "B",
         "score": {"ft": [1, 0], "ht": [0, 0]}}
    ]}
    (tmp_path / "2025-26" / "it.1.json").write_text(json.dumps(payload))
    rows, coverage = import_tree(tmp_path)
    assert len(rows) == 1
    assert coverage["competitions"] == ["Serie A"]
    assert coverage["labels"]["home_goals"] == 1
    assert coverage["labels"]["half_time_home_goals"] == 1
    assert coverage["labels"]["home_corners"] == 0
    assert coverage["labels"]["home_cards"] == 0
    assert "never" not in coverage["important_limit"].lower()


def test_duplicate_fixture_rows_are_not_double_counted(tmp_path: Path):
    payload = {"name": "Cup", "matches": [
        {"date": "2025-08-01", "team1": "A", "team2": "B", "score": {"ft": [1, 0]}},
        {"date": "2025-08-01", "team1": "a", "team2": "b", "score": {"ft": [1, 0]}}
    ]}
    (tmp_path / "cup.json").write_text(json.dumps(payload))
    rows, coverage = import_tree(tmp_path)
    assert len(rows) == 1
    assert coverage["duplicate_rows_skipped"] == 1


def test_non_json_and_invalid_json_files_are_reported_not_silently_ingested(tmp_path: Path):
    (tmp_path / "bad.json").write_text("{broken")
    rows, coverage = import_tree(tmp_path)
    assert rows == []
    assert len(coverage["files_rejected"]) == 1


def test_parses_openfootball_world_football_txt_with_explicit_year_and_ht(tmp_path: Path):
    from scripts.import_openfootball_cc0 import parse_football_txt

    source = tmp_path / "2024-25_ng1.txt"
    source.write_text(
        "= Nigeria Professional League 2024/2025\n"
        "# Date Mon Jan 08 2024 - Tue Dec 31 2024 (358d)\n"
        "# Teams 2\n"
        "# Matches 2\n"
        "» Matchday 1\n"
        "08.09.\n"
        " 16:00 Abia Warriors FC v Remo Stars FC 0-2 (0-0)\n"
        "09.09.\n"
        " 16:00 Lobi Stars FC v Akwa United FC\n",
        encoding="utf-8",
    )
    rows = parse_football_txt(source)
    assert len(rows) == 2
    assert rows[0]["date"] == "2024-09-08"
    assert rows[0]["competition"] == "NGA_1_premier-football-league"
    assert rows[0]["source_competition"] == "Nigeria Professional League 2024/2025"
    assert rows[0]["home_goals"] == 0
    assert rows[0]["away_goals"] == 2
    assert rows[0]["half_time_home_goals"] == 0
    assert rows[0]["half_time_away_goals"] == 0
    assert rows[1]["home_goals"] == ""
    assert rows[1]["home_corners"] == ""
    assert rows[0]["source_license"] == "CC0-1.0"


def test_football_txt_without_explicit_date_range_is_rejected(tmp_path: Path):
    from scripts.import_openfootball_cc0 import parse_football_txt
    source = tmp_path / "ambiguous.txt"
    source.write_text("= Unknown League\n08.09.\nA v B 1-0\n", encoding="utf-8")
    import pytest
    with pytest.raises(ValueError, match="Date range header"):
        parse_football_txt(source)


def test_import_tree_preserves_world_and_england_source_attribution(tmp_path: Path):
    england = tmp_path / "england"
    world = tmp_path / "world"
    england.mkdir()
    world.mkdir()
    (england / "league-one.txt").write_text(
        "= English League One 2024/2025\n"
        "# Date Mon Aug 01 2024 - Sat May 31 2025 (303d)\n"
        "# Teams 2\n# Matches 1\n"
        "» Matchday 1\n"
        "10.08.\n"
        " 15:00 Alpha FC v Beta FC 2-1 (1-0)\n",
        encoding="utf-8",
    )
    (world / "international.txt").write_text(
        "= International Friendly 2024\n"
        "# Date Mon Jan 01 2024 - Tue Dec 31 2024 (365d)\n"
        "# Teams 2\n# Matches 1\n"
        "12.03.\n"
        " 18:00 Gamma FC v Delta FC 1-1 (0-1)\n",
        encoding="utf-8",
    )
    rows, coverage = import_tree(tmp_path)
    by_comp = {row["competition"]: row for row in rows}
    assert by_comp["ENG_3_league-one"]["source_id"] == "openfootball/england"
    assert by_comp["International Friendly 2024"]["source_id"] == "openfootball/world"
    assert by_comp["ENG_3_league-one"]["source_url"] == "https://github.com/openfootball/england"
    assert by_comp["ENG_3_league-one"]["source_competition"] == "English League One 2024/2025"
    assert "openfootball/england" in coverage["source_ids"]
    assert all(row["home_cards"] == "" and row["away_cards"] == "" for row in rows)



def test_import_tree_preserves_england_json_source_and_url(tmp_path: Path):
    england = tmp_path / "england" / "2025-26"
    england.mkdir(parents=True)
    payload = {"name": "League One 2025/26", "matches": [
        {"date": "2025-08-02", "team1": "Alpha", "team2": "Beta",
         "score": {"ft": [2, 1], "ht": [1, 0]}}
    ]}
    (england / "3-league1.json").write_text(json.dumps(payload), encoding="utf-8")
    rows, coverage = import_tree(tmp_path)
    assert len(rows) == 1
    assert rows[0]["source_id"] == "openfootball/england"
    assert rows[0]["source_url"] == "https://github.com/openfootball/england"
    assert rows[0]["competition"] == "ENG_3_league-one"
    assert rows[0]["source_competition"] == "League One 2025/26"
    assert coverage["source_ids"] == ["openfootball/england"]


def test_parses_current_football_txt_month_day_headers_with_explicit_season_range(tmp_path: Path):
    from scripts.import_openfootball_cc0 import parse_football_txt

    source = tmp_path / "2025-26" / "3-league1.txt"
    source.parent.mkdir(parents=True)
    source.write_text(
        "= English League One 2025/26\n"
        "# Date Fri Aug 1 2025 - Tue Dec 29 2026 (515d)\n"
        "▪ 1. Round\n"
        "  Fri Aug 1 2025\n"
        "    19:00 Alpha FC v Beta FC 2-1 (1-0)\n"
        "  Sat Aug 2\n"
        "    14:00 Gamma FC v Delta FC 0-0\n"
        "  Tue Jan 6 2026\n"
        "    19:00 Epsilon FC v Zeta FC 1-0\n",
        encoding="utf-8",
    )
    rows = parse_football_txt(source, source_id="openfootball/england")
    assert [r["date"] for r in rows] == ["2025-08-01", "2025-08-02", "2026-01-06"]
    assert rows[0]["home_goals"] == 2
    assert rows[0]["half_time_home_goals"] == 1
    assert all(r["source_id"] == "openfootball/england" for r in rows)


def test_football_txt_repeated_month_day_uses_chronological_candidate(tmp_path: Path):
    from scripts.import_openfootball_cc0 import parse_football_txt

    source = tmp_path / "long-range.txt"
    source.write_text(
        "= Long Range League\n"
        "# Date Fri Aug 1 2025 - Tue Dec 29 2026 (515d)\n"
        "  Fri Aug 1 2025\n"
        "    12:00 Alpha v Beta 1-0\n"
        "  Sat Aug 2\n"
        "    12:00 Gamma v Delta 0-0\n"
        "  Sun Aug 1 2026\n"
        "    12:00 Epsilon v Zeta 2-0\n",
        encoding="utf-8",
    )
    rows = parse_football_txt(source)
    assert [r["date"] for r in rows] == ["2025-08-01", "2025-08-02", "2026-08-01"]



def test_import_tree_maps_additional_openfootball_repositories_without_losing_provenance(tmp_path: Path):
    for source, competition in (("italy", "Serie A"), ("europe", "Ligue 1")):
        root = tmp_path / source / "2026-27"
        root.mkdir(parents=True)
        (root / "matches.txt").write_text(
            f"= {competition} 2026/2027\n"
            "# Date Sat Aug 01 2026 - Thu Dec 31 2026 (152d)\n"
            "# Teams 2\n# Matches 1\n"
            "Sat Aug 01\n"
            "  16:00 Alpha FC v Beta FC 2-1 (1-0)\n",
            encoding="utf-8",
        )
    rows, coverage = import_tree(tmp_path)
    by_comp = {r["competition"]: r for r in rows}
    assert by_comp["ITA_1_serie-a"]["source_id"] == "openfootball/italy"
    assert by_comp["Ligue 1 2026/2027"]["source_id"] == "openfootball/europe"
    assert by_comp["ITA_1_serie-a"]["source_url"] == "https://github.com/openfootball/italy"
    assert by_comp["ITA_1_serie-a"]["source_competition"] == "Serie A 2026/2027"
    assert set(coverage["source_ids"]) == {"openfootball/italy", "openfootball/europe"}
