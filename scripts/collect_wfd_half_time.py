"""Collect CC-BY-4.0 World Football Database half-time score labels.

The upstream archive excludes football-data.co.uk and commercial API rows. This
collector uses only explicitly mapped competitions and observed half-time scores;
it does not infer missing values or add full-time results as half-time labels.
"""
from __future__ import annotations

import argparse
import csv
import io
from datetime import date as date_type
import urllib.request
import zipfile
from pathlib import Path

URL = "https://huggingface.co/datasets/mattcrawford/world-football-match-results/resolve/main/wfd-match-results-v1.0.0.zip"
FIELDS = [
    "date", "competition", "home_team", "away_team", "home_corners",
    "away_corners", "home_cards", "away_cards", "half_time_home_goals",
    "half_time_away_goals", "first5_goal",
]
COMPETITIONS = {
    "English Premier League": "ENG_1_premier-league",
    "English Championship": "ENG_2_championship",
    "English National League": "ENG_5_national-league",
    "Dutch Eredivisie": "NED_1_eredivisie",
    "Italian Serie B": "ITA_2_serie-b",
    "Portuguese Primeira Liga": "POR_1_primeira-liga",
    "Scottish Premiership": "SCO_1_premiership",
    "Segunda División de España": "ESP_2_segunda-division",
    "UEFA Champions League": "UEFA_1_champions-league",
    "UEFA Europa League": "UEFA_1_europa-league",
    "UEFA Conference League": "UEFA_1_conference-league",
    "Austrian Bundesliga": "AUT_1_bundesliga",
    "Österr. Bundesliga": "AUT_1_bundesliga",
}


def normalize_archive(archive: bytes) -> list[dict]:
    rows = []
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        matches_files = [
            name for name in bundle.namelist()
            if name.endswith("/data/matches.csv") or name == "data/matches.csv"
        ]
        if len(matches_files) != 1:
            raise ValueError(f"Expected exactly one data/matches.csv, found {len(matches_files)}")
        with bundle.open(matches_files[0]) as raw:
            stream = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            reader = csv.DictReader(stream)
            required = {
                "date", "competition_name", "home_team", "away_team",
                "ht_home_goals", "ht_away_goals",
            }
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise ValueError("WFD matches.csv missing columns: " + ", ".join(sorted(missing)))
            for row in reader:
                competition = COMPETITIONS.get((row.get("competition_name") or "").strip())
                date = (row.get("date") or "").strip()
                home = (row.get("home_team") or "").strip()
                away = (row.get("away_team") or "").strip()
                ht_home = (row.get("ht_home_goals") or "").strip()
                ht_away = (row.get("ht_away_goals") or "").strip()
                if not competition or not date or not home or not away:
                    continue
                try:
                    date_type.fromisoformat(date)
                except ValueError:
                    # Public datasets can contain malformed calendar dates; never
                    # pass these rows into the chronological model splitter.
                    continue
                # Keep only explicitly observed complete half-time labels.
                if not ht_home or not ht_away:
                    continue
                try:
                    h, a = int(ht_home), int(ht_away)
                except ValueError:
                    continue
                if h < 0 or a < 0:
                    continue
                rows.append({
                    "date": date, "competition": competition, "home_team": home,
                    "away_team": away, "home_corners": "", "away_corners": "",
                    "home_cards": "", "away_cards": "",
                    "half_time_home_goals": str(h), "half_time_away_goals": str(a),
                    "first5_goal": "",
                })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", help="Use an existing WFD ZIP instead of downloading.")
    parser.add_argument("--output", default="/tmp/wfd-half-time.csv")
    args = parser.parse_args()
    if args.archive:
        archive = Path(args.archive).read_bytes()
    else:
        request = urllib.request.Request(
            URL, headers={"User-Agent": "PredictiveWinning-CC-BY-research/1.0"}
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            archive = response.read()
    rows = normalize_archive(archive)
    if len(rows) < 200:
        raise SystemExit(f"Only {len(rows)} licensed half-time labels found; refusing thin training input.")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print({
        "source": "World Football Database openly licensed subset",
        "license": "CC BY 4.0",
        "matches_with_half_time_labels": len(rows),
        "competitions": len({row["competition"] for row in rows}),
        "latest_label_date": max(row["date"] for row in rows),
        "raw_data_committed": False,
        "output": str(output),
    })


if __name__ == "__main__":
    main()
