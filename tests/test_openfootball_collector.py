from datetime import date
import pytest
from scripts.collect_openfootball_league_one import parse_results

SAMPLE="""= English League One 2025/26
  Fri Aug 1 2025
    19:00  Luton Town              v AFC Wimbledon            1-0 (0-0)
  Sat Aug 2
    11:30  Cardiff City            v Peterborough United      2-1 (0-1)
    14:00  Blackpool FC            v Stevenage FC             2-3 (1-2)
  Sat Jan 31
    14:00  Bradford City           v Luton Town               2-1 (1-0)
"""

def test_parser_keeps_published_scores_and_provenance():
    rows,rejected=parse_results(SAMPLE,today=date(2026,2,1),min_records=1)
    assert len(rows)==4
    assert rows[0]["date"]=="2025-08-01"
    assert rows[0]["home_goals"]==1 and rows[0]["half_time_home_goals"]=="0"
    assert rows[-1]["date"]=="2026-01-31"
    assert rows[0]["competition"]=="ENG_3_league-one"
    assert rows[0]["license"]=="CC0-1.0"
    assert rejected["future"]==0

def test_parser_rejects_future_results_and_deduplicates():
    rows,rejected=parse_results(SAMPLE+"  Sat Feb 7\n    14:00  Duplicate FC            v Other FC                 1-0\n",
        today=date(2026,2,1),min_records=1)
    assert len(rows)==4
    assert rejected["future"]==1

def test_parser_rejects_insufficient_real_rows():
    with pytest.raises(ValueError,match="need at least 5"):
        parse_results(SAMPLE,today=date(2026,2,1),min_records=5)
