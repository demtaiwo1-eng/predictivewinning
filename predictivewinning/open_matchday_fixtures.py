"""Fixture-only fallback from open-matchday for non-commercial research.

This source has no odds, market identifiers or live status. It must never be
used to create a SportyBet share code or to imply a qualified selection.
See https://github.com/oladeeayo/open-matchday and its DISCLAIMER.md.
"""
from __future__ import annotations
import csv
import io
import re
import urllib.request
import zipfile
from datetime import datetime, timezone, timedelta

ARCHIVE_URL = "https://github.com/oladeeayo/open-matchday/archive/refs/heads/master.zip"
SOURCE_URL = "https://github.com/oladeeayo/open-matchday"
CET_FIXED_OFFSET = timezone(timedelta(hours=1))


def normalize_archive(archive: bytes, captured_at: datetime | None = None) -> dict:
    captured_at = captured_at or datetime.now(timezone.utc)
    fixtures = []
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        names = sorted(
            name for name in bundle.namelist()
            if re.search(r"/data/[^/]+/fixtures_\d+\.csv$", name)
        )
        for name in names:
            competition = name.split("/data/", 1)[1].split("/", 1)[0]
            with bundle.open(name) as raw:
                stream = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
                for row in csv.DictReader(stream):
                    date = str(row.get("date") or "").strip()
                    home = str(row.get("home") or "").strip()
                    away = str(row.get("away") or "").strip()
                    if not (date and home and away):
                        continue
                    time_value = str(row.get("time") or "").strip()
                    kickoff = None
                    if time_value:
                        try:
                            kickoff = datetime.fromisoformat(
                                f"{date}T{time_value}:00+01:00"
                            ).isoformat()
                        except ValueError:
                            kickoff = None
                    identity = "|".join((competition, date, home, away))
                    fixtures.append({
                        "event_id": "open-matchday:" + identity,
                        "id": "open-matchday:" + identity,
                        "home": home,
                        "away": away,
                        "league": competition,
                        "competition": competition,
                        "country": competition.split("_", 1)[0],
                        "kickoff": kickoff,
                        "kickoff_ms": int(datetime.fromisoformat(kickoff).timestamp() * 1000) if kickoff else None,
                        "status": "upcoming",
                        "markets": [],
                        "fixture_source": SOURCE_URL,
                        "odds_available": False,
                    })
    return {
        "source": "open-matchday (fixture-only, non-commercial research fallback)",
        "source_url": SOURCE_URL,
        "captured_at": captured_at.astimezone(timezone.utc).isoformat(),
        "timezone": "UTC; source kickoff convention is fixed UTC+1",
        "fixtures": fixtures,
        "fixture_count": len(fixtures),
        "market_ids_requested": [],
        "official_developer_api": False,
        "coverage_scope": "competitions and fixtures published in open-matchday",
        "fallback_mode": "fixture_only_no_odds_or_market_ids",
        "wager_placed": False,
    }


def fetch_fixtures() -> dict:
    request = urllib.request.Request(
        ARCHIVE_URL,
        headers={"User-Agent": "PredictiveWinning-noncommercial-research/1.0"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        return normalize_archive(response.read())
