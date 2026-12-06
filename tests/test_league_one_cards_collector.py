from scripts.collect_league_one_cards_candidates import normalize_rows


def test_league_one_candidate_collector_sums_only_observed_yellow_and_red_cards():
    csv_text = """date,home,away,home_yellow,away_yellow,home_red,away_red,source
2026-11-01,Alpha,Beta,2,3,1,0,fixturedl
2026-11-02,Gamma,Delta,,,,,fixturedl
"""
    rows, metadata = normalize_rows(csv_text)
    assert len(rows) == 1
    assert rows[0]["home_cards"] == 3
    assert rows[0]["away_cards"] == 3
    assert rows[0]["cards_source_id"] == "open_matchday"
    assert rows[0]["cards_definition"] == "yellow_plus_red"
    assert metadata["invalid_or_unlabelled_rows"] == 1


def test_league_one_candidate_collector_preserves_real_fixture_dates():
    csv_text = """date,home,away,home_yellow,away_yellow,home_red,away_red
2026-12-01,Reading,Doncaster Rovers,1,2,0,0
"""
    rows, metadata = normalize_rows(csv_text)
    assert rows[0]["date"] == "2026-12-01"
    assert metadata["first_label_date"] == "2026-12-01"
    assert metadata["latest_label_date"] == "2026-12-01"
