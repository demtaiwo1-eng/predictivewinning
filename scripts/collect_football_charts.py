#!/usr/bin/env python3
"""Collect CC-BY-4.0 Football Charts match scores, half-time scores and goal times.

Source: Devetak, D. (2026), Football Match Results and Goal Timing, 92 Leagues
(2023-2026), Zenodo record 23348754, version 2026.10, CC BY 4.0.

Country-scoped mappings cover supported leagues across the source's 42 countries.
Unknown country labels are skipped rather than merged ambiguously. Half-time scores
are retained only when explicitly present. First-five-minute labels are derived
only when every scored goal has a corresponding recorded minute; a 0-0 match is
a verified negative. Corners and cards are never inferred from this dataset.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import urllib.request
import unicodedata
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

RECORD_ID = "23348754"
RECORD_URL = f"https://zenodo.org/api/records/{RECORD_ID}"
DOI = "10.5281/zenodo.23348754"
ATTRIBUTION = (
    "Devetak, D. (2026). Football Match Results and Goal Timing, 92 Leagues "
    "(2023-2026), version 2026.10. Zenodo. "
    f"https://doi.org/{DOI}. CC BY 4.0."
)
FIELDS = [
    "date", "competition", "home_team", "away_team", "home_corners",
    "away_corners", "home_cards", "away_cards", "half_time_home_goals",
    "half_time_away_goals", "first5_goal",
]
COMPETITIONS = {
    ("england", "premier league"): "ENG_1_premier-league",
    ("england", "english premier league"): "ENG_1_premier-league",
    ("spain", "laliga"): "ESP_1_la-liga",
    ("spain", "la liga"): "ESP_1_la-liga",
    ("spain", "primera division"): "ESP_1_la-liga",
    ("italy", "serie a"): "ITA_1_serie-a",
    ("italy", "italian serie a"): "ITA_1_serie-a",
    ("france", "ligue 1"): "FRA_1_ligue-1",
    ("france", "french ligue 1"): "FRA_1_ligue-1",
    ("germany", "bundesliga"): "GER_1_bundesliga",
    ("germany", "german bundesliga"): "GER_1_bundesliga",
    ("brazil", "brasileiro serie a"): "BRA_1_serie-a",
    ("brazil", "brasileiro serie b"): "BRA_2_serie-b",
    ("argentina", "primera division"): "ARG_1_primera-division",
    ("mexico", "liga mx"): "MEX_1_liga-mx",
    ("australia", "a-league"): "AUS_1_a-league",
    ("japan", "j1 league"): "JPN_1_j1-league",
    ("china", "super league"): "CHN_1_super-league",
    ("netherlands", "eredivisie"): "NED_1_eredivisie",
    ("portugal", "primeira liga"): "POR_1_primeira-liga",
    ("scotland", "premiership"): "SCO_1_premiership",
    ("austria", "bundesliga"): "AUT_1_bundesliga",
    ("switzerland", "super league"): "SUI_1_super-league",
    ("belgium", "first division a"): "BEL_1_first-division-a",
    ("turkey", "super lig"): "TUR_1_super-lig",
    ("greece", "super league"): "GRE_1_super-league",
    ("morocco", "botola pro 1"): "MAR_1_botola-pro-1",
    ("israel", "premier league"): "ISR_1_premier-league",
    ("south africa", "premier league"): "RSA_1_premier-league",
    ("colombia", "primera a"): "COL_1_primera-a",
    ("usa", "major league soccer"): "USA_1_mls",
    ("costa rica", "primera division"): "CRC_1_primera-division",
    ("czech republic", "first league"): "CZE_1_first-league",
    ("russia", "premier league"): "RUS_1_premier-league",
    ("hungary", "nemzeti bajnoksag i"): "HUN_1_nemzeti-bajnoksag-i",
    ("egypt", "premiership"): "EGY_1_premiership",
    ("saudi arabia", "saudi professional league"): "SAU_1_pro-league",
    ("nigeria", "premier football league"): "NGA_1_premier-football-league",
}

# Country-prefixed fallback keys let independently labelled lower divisions
# participate without merging same-named leagues from different countries.
COUNTRY_CODES = {
    "albania": "ALB", "algeria": "ALG", "andorra": "AND", "argentina": "ARG",
    "armenia": "ARM", "australia": "AUS", "austria": "AUT", "azerbaijan": "AZE",
    "belarus": "BLR", "bosnia and herzegovina": "BIH", "ghana": "GHA",
    "gibraltar": "GIB", "kenya": "KEN", "kosovo": "KVX", "liechtenstein": "LIE",
    "luxembourg": "LUX", "malawi": "MWI", "malta": "MLT", "moldova": "MDA",
    "montenegro": "MNE", "north macedonia": "MKD", "northern ireland": "NIR",
    "rwanda": "RWA", "san marino": "SMR", "senegal": "SEN", "tanzania": "TAN",
    "uganda": "UGA", "zambia": "ZAM", "zimbabwe": "ZIM", "wales": "WAL",
    "belgium": "BEL", "brazil": "BRA", "bulgaria": "BUL", "canada": "CAN",
    "chile": "CHI", "china": "CHN", "colombia": "COL", "costa rica": "CRC",
    "croatia": "CRO", "cyprus": "CYP", "czech republic": "CZE", "czechia": "CZE",
    "egypt": "EGY", "el salvador": "SLV", "denmark": "DEN",
    "england": "ENG", "estonia": "EST", "finland": "FIN", "france": "FRA",
    "germany": "GER", "greece": "GRE", "hungary": "HUN", "iceland": "ISL",
    "india": "IND", "indonesia": "IDN", "ireland": "IRL",
    "republic of ireland": "IRL", "israel": "ISR", "italy": "ITA",
    "morocco": "MAR", "nigeria": "NGA",
    "japan": "JPN", "latvia": "LVA", "lithuania": "LTU", "mexico": "MEX",
    "netherlands": "NED", "new zealand": "NZL", "northern ireland": "NIR",
    "norway": "NOR", "poland": "POL", "portugal": "POR", "romania": "ROU",
    "russia": "RUS", "saudi arabia": "SAU", "scotland": "SCO",
    "serbia": "SRB", "slovakia": "SVK", "slovenia": "SVN",
    "south africa": "RSA", "south korea": "KOR",
    "korea republic": "KOR", "spain": "ESP", "sweden": "SWE",
    "switzerland": "SUI", "turkey": "TUR", "turkiye": "TUR",
    "ukraine": "UKR", "usa": "USA", "united states": "USA",
    "united arab emirates": "UAE", "uae": "UAE", "peru": "PER",
    "uruguay": "URU", "ecuador": "ECU", "paraguay": "PAR", "bolivia": "BOL",
    "venezuela": "VEN", "panama": "PAN", "honduras": "HON",
    "united states of america": "USA", "wales": "WAL",
}


def competition_id(country: str, league_name: str) -> str | None:
    country_key, league_key = _norm(country), _norm(league_name)
    known = COMPETITIONS.get((country_key, league_key))
    if known:
        return known
    country_code = COUNTRY_CODES.get(country_key)
    if not country_code or not league_key:
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", league_key).strip("-")
    return f"{country_code}_{slug}" if slug else None


def _norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", value.strip().casefold())


def _parse_date(row: dict) -> str | None:
    kickoff = str(row.get("kickoff_utc") or "").strip()
    if kickoff:
        try:
            parsed = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return None
            return parsed.astimezone(timezone.utc).date().isoformat()
        except ValueError:
            return None
    raw = str(row.get("match_date") or "").strip()
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return None


def _half_time(value: str) -> tuple[str, str] | None:
    match = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", str(value or ""))
    if not match:
        return None
    return match.group(1), match.group(2)


def _goal_minutes(value: str) -> list[int] | None:
    value = str(value or "").strip()
    if not value:
        return []
    tokens = [part.strip() for part in value.split(",")]
    if not tokens or any(not re.fullmatch(r"\d{1,3}", token) for token in tokens):
        return None
    minutes = [int(token) for token in tokens]
    if any(minute < 1 or minute > 130 for minute in minutes):
        return None
    return minutes


def _first5(row: dict) -> str:
    try:
        total = int(row.get("total_goals") or "")
        home = int(row.get("home_goals") or "")
        away = int(row.get("away_goals") or "")
    except (TypeError, ValueError):
        return ""
    if min(total, home, away) < 0 or home + away != total:
        return ""
    minutes = _goal_minutes(row.get("all_goal_times", ""))
    if minutes is None or len(minutes) != total:
        return ""
    return str(int(any(1 <= minute <= 5 for minute in minutes)))


def normalize_archive(archive: bytes) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    competition_counts: Counter[str] = Counter()
    half_time_counts: Counter[str] = Counter()
    first5_counts: Counter[str] = Counter()
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        candidates = []
        for name in bundle.namelist():
            if not name.lower().endswith(".csv"):
                continue
            with bundle.open(name) as raw:
                header = next(csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")), [])
            required = {
                "league_name", "country", "match_date", "home_team", "away_team",
                "ht_result", "home_goals", "away_goals", "total_goals", "all_goal_times",
            }
            if required.issubset(set(header)):
                candidates.append(name)
        if len(candidates) != 1:
            raise ValueError(
                "Expected exactly one Football Charts matches CSV with the documented columns; "
                f"found {len(candidates)}"
            )
        with bundle.open(candidates[0]) as raw:
            stream = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            for source_row in csv.DictReader(stream):
                competition = competition_id(
                    source_row.get("country", ""),
                    source_row.get("league_name", ""),
                )
                if not competition:
                    continue
                match_date = _parse_date(source_row)
                home = str(source_row.get("home_team") or "").strip()
                away = str(source_row.get("away_team") or "").strip()
                if not match_date or not home or not away:
                    continue
                row = {
                    "date": match_date,
                    "competition": competition,
                    "home_team": home,
                    "away_team": away,
                    "home_corners": "",
                    "away_corners": "",
                    "home_cards": "",
                    "away_cards": "",
                    "half_time_home_goals": "",
                    "half_time_away_goals": "",
                    "first5_goal": "",
                }
                half = _half_time(source_row.get("ht_result", ""))
                if half:
                    row["half_time_home_goals"], row["half_time_away_goals"] = half
                    half_time_counts[competition] += 1
                row["first5_goal"] = _first5(source_row)
                if row["first5_goal"] != "":
                    first5_counts[competition] += 1
                if row["half_time_home_goals"] == "" and row["first5_goal"] == "":
                    continue
                rows.append(row)
                competition_counts[competition] += 1

    report = {
        "source": "Football Charts",
        "dataset": "Football Match Results and Goal Timing, 92 Leagues (2023-2026)",
        "version": "2026.10",
        "record_id": RECORD_ID,
        "doi": DOI,
        "license": "CC BY 4.0",
        "attribution": ATTRIBUTION,
        "rows": len(rows),
        "competitions": dict(sorted(competition_counts.items())),
        "half_time_labels_by_competition": dict(sorted(half_time_counts.items())),
        "first5_labels_by_competition": dict(sorted(first5_counts.items())),
        "latest_label_date": max((row["date"] for row in rows), default=None),
        "corners_and_cards_provided": False,
        "notes": [
            "Only observed half-time scores are retained.",
            "First-five labels require complete goal-minute coverage; 0-0 is a verified negative.",
            "No corners or cards are inferred.",
            "Country-scoped mappings cover the source's published leagues; unsupported country labels are skipped.",
        ],
    }
    return rows, report


def download_archive() -> tuple[bytes, dict]:
    """Download the pinned CC-BY release, falling back to its publisher mirror.

    Zenodo's record API has intermittently returned an empty files list for this
    record. The publisher documents a byte-identical mirror and the SHA-256 of
    the CSV inside the ZIP; verify that payload before admitting any rows.
    """
    record_error = None
    archive = None
    source = None
    request = urllib.request.Request(
        RECORD_URL, headers={"User-Agent": "PredictiveWinning-CC-BY-research/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            record = json.load(response)
        metadata = record.get("metadata") or {}
        license_info = metadata.get("license") or {}
        license_id = license_info.get("id") if isinstance(license_info, dict) else str(license_info)
        normalized_license = _norm(license_id).replace("_", "-")
        if normalized_license not in {"cc-by-4.0", "cc-by"}:
            raise ValueError(f"Zenodo record licence is not verified as CC BY 4.0: {license_id!r}")
        zip_files = [
            item for item in record.get("files", [])
            if str(item.get("key", "")).lower().endswith(".zip")
        ]
        if len(zip_files) == 1:
            file_info = zip_files[0]
            download_url = (file_info.get("links") or {}).get("self")
            if not download_url:
                raise ValueError("Zenodo ZIP has no direct download URL")
            request = urllib.request.Request(
                download_url, headers={"User-Agent": "PredictiveWinning-CC-BY-research/1.0"}
            )
            with urllib.request.urlopen(request, timeout=120) as response:
                candidate = response.read()
            checksum = str(file_info.get("checksum") or "")
            if checksum.startswith("md5:"):
                actual = "md5:" + hashlib.md5(candidate).hexdigest()
            elif checksum.startswith("sha256:"):
                actual = "sha256:" + hashlib.sha256(candidate).hexdigest()
            else:
                raise ValueError(f"Unsupported or missing Zenodo checksum: {checksum!r}")
            if actual != checksum:
                raise ValueError("Zenodo archive checksum mismatch")
            archive = candidate
            source = {
                "record_id": RECORD_ID, "doi": DOI, "license": "CC BY 4.0",
                "file_name": file_info.get("key"), "archive_checksum": checksum,
                "download_source": "Zenodo API", "attribution": ATTRIBUTION,
            }
        else:
            record_error = f"Zenodo record listed {len(zip_files)} ZIP files"
    except Exception as exc:
        record_error = f"{type(exc).__name__}: {exc}"

    if archive is None:
        mirror_url = (
            "https://www.football-charts.com/zh-cn/files/"
            "football_charts_matches_v2026.10.zip"
        )
        request = urllib.request.Request(
            mirror_url, headers={"User-Agent": "PredictiveWinning-CC-BY-research/1.0"}
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            archive = response.read()
        source = {
            "record_id": RECORD_ID, "doi": DOI, "license": "CC BY 4.0",
            "file_name": "football_charts_matches_v2026.10.zip",
            "download_source": "publisher mirror",
            "zenodo_api_fallback_reason": record_error,
            "attribution": ATTRIBUTION,
        }

    # The publisher publishes the SHA-256 of the CSV payload (the ZIP itself
    # can be repackaged). Verify it before parsing or using the source data.
    expected_csv_sha256 = (
        "08d1a0863d703550fe6e7fb1ef9faed4ea3cea95c664012373b1a1e1f159be10"
    )
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        csv_names = [name for name in bundle.namelist() if name.lower().endswith(".csv")]
        if len(csv_names) != 1:
            raise ValueError(
                f"Expected exactly one CSV in Football Charts ZIP, found {len(csv_names)}"
            )
        actual_csv_sha256 = hashlib.sha256(bundle.read(csv_names[0])).hexdigest()
    if actual_csv_sha256 != expected_csv_sha256:
        raise ValueError(
            "Football Charts CSV SHA-256 mismatch: "
            f"expected {expected_csv_sha256}, got {actual_csv_sha256}"
        )
    source["csv_sha256"] = actual_csv_sha256
    source["csv_file_name"] = csv_names[0]
    return archive, source


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", help="Use a local Zenodo ZIP instead of downloading.")
    parser.add_argument("--output", default="/tmp/football-charts-half-time.csv")
    parser.add_argument("--report", default="/tmp/football-charts-coverage.json")
    args = parser.parse_args()
    if args.archive:
        archive = Path(args.archive).read_bytes()
        source = {
            "record_id": RECORD_ID, "doi": DOI, "license": "CC BY 4.0",
            "file_name": Path(args.archive).name, "attribution": ATTRIBUTION,
        }
    else:
        archive, source = download_archive()
    rows, report = normalize_archive(archive)
    report["source_file"] = source
    if len(rows) < 500:
        raise SystemExit(
            f"Only {len(rows)} mapped rows found; refusing thin Football Charts input."
        )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "report": str(report_path),
        "rows": len(rows),
        "half_time_labels": sum(bool(row["half_time_home_goals"]) for row in rows),
        "first5_labels": sum(row["first5_goal"] != "" for row in rows),
        "latest_label_date": report["latest_label_date"],
        "license": "CC BY 4.0",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
