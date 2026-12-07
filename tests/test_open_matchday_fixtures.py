import io
import zipfile
from datetime import datetime, timezone
from predictivewinning.open_matchday_fixtures import normalize_archive


def test_open_matchday_fallback_is_fixture_only_and_never_claims_odds():
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(
            "open-matchday-master/data/ENG_5_national-league/fixtures_2627.csv",
            "gw,date,time,home,away\n12,2026-12-08,19:45,Team A,Team B\n",
        )
    snapshot = normalize_archive(
        archive.getvalue(),
        captured_at=datetime(2026, 12, 7, tzinfo=timezone.utc),
    )
    assert snapshot["fixture_count"] == 1
    fixture = snapshot["fixtures"][0]
    assert fixture["competition"] == "ENG_5_national-league"
    assert fixture["kickoff"].endswith("+01:00")
    assert fixture["markets"] == []
    assert fixture["odds_available"] is False
    assert snapshot["fallback_mode"] == "fixture_only_no_odds_or_market_ids"
    assert snapshot["wager_placed"] is False
