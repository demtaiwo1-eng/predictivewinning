#!/usr/bin/env python3
"""Normalize locally downloaded OpenFootball CC0 JSON into the model CSV schema.

Only observed fields are copied. Missing half-time, corner, card and first-five
labels remain blank; this importer never derives event labels from full-time scores.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

FIELDS = [
    "date", "competition", "source_competition", "home_team", "away_team",
    "home_goals", "away_goals",
    "half_time_home_goals", "half_time_away_goals",
    "home_corners", "away_corners", "home_cards", "away_cards",
    "first5_goal", "source_id", "source_url", "source_license",
    "source_file", "source_match_id",
]

COUNTRY_CODES = {
    "albania": "ALB", "algeria": "ALG", "andorra": "AND", "argentina": "ARG",
    "armenia": "ARM", "australia": "AUS", "austria": "AUT", "azerbaijan": "AZE",
    "belarus": "BLR", "belgium": "BEL", "bolivia": "BOL",
    "bosnia and herzegovina": "BIH", "brazil": "BRA", "bulgaria": "BUL",
    "canada": "CAN", "chile": "CHI", "china": "CHN", "colombia": "COL",
    "costa rica": "CRC", "croatia": "CRO", "cyprus": "CYP",
    "czech republic": "CZE", "denmark": "DEN", "ecuador": "ECU", "egypt": "EGY",
    "el salvador": "SLV", "england": "ENG", "estonia": "EST", "finland": "FIN",
    "france": "FRA", "germany": "GER", "ghana": "GHA", "gibraltar": "GIB",
    "greece": "GRE", "hungary": "HUN", "iceland": "ISL", "india": "IND",
    "indonesia": "IDN", "ireland": "IRL", "israel": "ISR", "italy": "ITA",
    "japan": "JPN", "kenya": "KEN", "kosovo": "KVX", "latvia": "LVA",
    "liechtenstein": "LIE", "lithuania": "LTU", "luxembourg": "LUX",
    "malawi": "MWI", "malta": "MLT", "mexico": "MEX", "moldova": "MDA",
    "montenegro": "MNE", "morocco": "MAR", "netherlands": "NED",
    "new zealand": "NZL", "nigeria": "NGA", "north macedonia": "MKD",
    "northern ireland": "NIR", "norway": "NOR", "panama": "PAN",
    "paraguay": "PAR", "peru": "PER", "poland": "POL", "portugal": "POR",
    "romania": "ROU", "russia": "RUS", "rwanda": "RWA", "saudi arabia": "SAU",
    "san marino": "SMR", "scotland": "SCO", "senegal": "SEN", "serbia": "SRB",
    "slovakia": "SVK", "slovenia": "SVN", "south africa": "RSA",
    "south korea": "KOR", "spain": "ESP", "sweden": "SWE", "switzerland": "SUI",
    "tanzania": "TAN", "turkey": "TUR", "türkiye": "TUR", "uganda": "UGA",
    "ukraine": "UKR", "united arab emirates": "UAE", "united states": "USA",
    "uruguay": "URU", "venezuela": "VEN", "wales": "WAL", "zambia": "ZAM",
    "zimbabwe": "ZIM",
}


def _competition_scope(source_id: str, explicit_scope: str | None = None) -> str:
    return (explicit_scope or source_id.rsplit("/", 1)[-1]).strip().casefold()


def _competition_cleaned(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"\s+(?:19|20)\d{2}(?:\s*[-/]\s*(?:\d{2}|20\d{2}))?$", "", value).strip()


def _competition_token(value: str) -> str:
    token = re.sub(r"[^a-z0-9]+", "", _competition_cleaned(value).casefold())
    # Some upstream competition labels append a bare season year without a
    # separator format; remove a terminal four-digit year as a final guard.
    return re.sub(r"(?:19|20)\d{2}$", "", token)


def canonical_competition(name: str, source_id: str = "", scope: str | None = None) -> str:
    """Map only unambiguous OpenFootball league labels to stable competition IDs."""
    token = _competition_token(name)
    group = _competition_scope(source_id, scope)
    aliases = {
        "englishpremierleague": "ENG_1_premier-league",
        "englishchampionship": "ENG_2_championship",
        "englishleagueone": "ENG_3_league-one",
        "englishleaguetwo": "ENG_4_league-two",
        "englishnationallleague": "ENG_5_national-league",
        "italianseriea": "ITA_1_serie-a",
        "italianserieb": "ITA_2_serie-b",
        "frenchligue1": "FRA_1_ligue-1",
        "frenchligue2": "FRA_2_ligue-2",
        "deutschebundesliga": "GER_1_bundesliga",
        "germanbundesliga": "GER_1_bundesliga",
        "deutsche2bundesliga": "GER_2_2-bundesliga",
        "deutsche3liga": "GER_3_3-liga",
        "spanishprimeradivision": "ESP_1_la-liga",
        "spainprimeradivision": "ESP_1_la-liga",
        "spainsegundadivision": "ESP_2_segunda-division",
        "germanybundesliga": "GER_1_bundesliga",
        "austriabundesliga": "AUT_1_bundesliga",
        "osterreichbundesliga": "AUT_1_bundesliga",
        "primeradivisiondeespana": "ESP_1_la-liga",
        "spainprimeradivision": "ESP_1_la-liga",
        "segundadivisiondeespana": "ESP_2_segunda-division",
        "spainsegundadivision": "ESP_2_segunda-division",
        "portugueseprimeiraliga": "POR_1_primeira-liga",
        "scottishpremiership": "SCO_1_premiership",
        "netherlandseredivisie": "NED_1_eredivisie",
        "swisssuperleague": "SUI_1_super-league",
        "belgiumfirstdivisiona": "BEL_1_first-division-a",
        "turkicsuperlig": "TUR_1_super-lig",
        "turkishsuperlig": "TUR_1_super-lig",
        "greeksuperleague": "GRE_1_super-league",
        "argentinaprimeradivision": "ARG_1_primera-division",
        "ligamx": "MEX_1_liga-mx",
        "australiaaleague": "AUS_1_a-league",
        "brasileiroseriea": "BRA_1_serie-a",
        "japanj1league": "JPN_1_j1-league",
        "chinasuperleague": "CHN_1_super-league",
        "uefachampionsleague": "UEFA_1_champions-league",
        "uefaeuropaleague": "UEFA_1_europa-league",
        "uefaeuropaconferenceleague": "UEFA_1_conference-league",
        "cafchampionsleague": "CAF_1_champions-league",
        "moroccobotolapro1": "MAR_1_botola-pro-1",
        "israelpremierleague": "ISR_1_premier-league",
        "israelnationalleague": "ISR_2_national-league",
        "nigeriaprofessionalleague": "NGA_1_premier-football-league",
        "nigeriapremierfootballleague": "NGA_1_premier-football-league",
        "egyptpremiership": "EGY_1_premiership",
        "saudiarabiasaudiprofessionalleague": "SAU_1_pro-league",
        "southafricapremierleague": "RSA_1_premier-league",
        "colombiaprimeraA".casefold(): "COL_1_primera-a",
        "copalibertadores": "CONMEBOL_1_copa-libertadores",
        "majorleaguesoccer": "USA_1_mls",
        "costaricaprimeradivision": "CRC_1_primera-division",
        "ligadeexpansionmx": "MEX_2_liga-de-expansion",
        "ascensomx": "MEX_2_liga-de-expansion",
        "czechrepublicfirstleague": "CZE_1_first-league",
        "russiapremierleague": "RUS_1_premier-league",
        "hungariannemzetibajnoksagi": "HUN_1_nemzeti-bajnoksag-i",
        "turkish1lig": "TUR_2_1-lig",
        "swisschallengeleague": "SUI_2_challenge-league",
        "osterreich2liga": "AUT_2_2-liga",
        "osterreichbundesliga": "AUT_1_bundesliga",
        "osterr2liga": "AUT_2_2-liga",
        "osterrbundesliga": "AUT_1_bundesliga",
        "englandpremierleague": "ENG_1_premier-league",
        "englishpremierleague": "ENG_1_premier-league",
        "copasudamericana": "CONMEBOL_2_copa-sudamericana",
        "concacafchampionsleague": "CONCACAF_1_champions-league",
        "uefaconferenceleague": "UEFA_1_conference-league",
        "englisheflcup": "ENG_efl-cup",
        "englishfacup": "ENG_fa-cup",
        "frenchcoupedefrance": "FRA_coupe-de-france",
        "dfbpokal": "GER_dfb-pokal",
        "ofbcup": "AUT_ofb-cup",
        "italianseriecnorthcentraleast": "ITA_3_serie-c-north-central-east",
        "italianseriecnorthcentralwest": "ITA_3_serie-c-north-central-west",
        "italianseriecsouth": "ITA_3_serie-c-south",
        "portuguesesegundaliga": "POR_2_segunda-liga",
        "northernirishpremiership": "NIR_premiership",
        "sanmarinesechampionship": "SMR_championship",
        "liechtensteinerpokal": "LIE_pokal",
        "welshpremierleague": "WAL_premier-league",
        "turkiyekupasi": "TUR_kupasi",
        "brazilianserieb": "BRA_2_serie-b",
        "brasileiroserieb": "BRA_2_serie-b",
        "hungariancup": "HUN_cup",
    }
    if token in aliases:
        return aliases[token]
    scoped = {
        ("england", "premierleague"): "ENG_1_premier-league",
        ("england", "championship"): "ENG_2_championship",
        ("england", "leagueone"): "ENG_3_league-one",
        ("england", "leaguetwo"): "ENG_4_league-two",
        ("england", "nationallleague"): "ENG_5_national-league",
        ("italy", "seriea"): "ITA_1_serie-a",
        ("italy", "serieb"): "ITA_2_serie-b",
        ("italy", "coppaitalia"): "ITA_coppa-italia",
        ("espana", "laliga"): "ESP_1_la-liga",
        ("espana", "primeradivision"): "ESP_1_la-liga",
        ("espana", "segundadivision"): "ESP_2_segunda-division",
        ("austria", "bundesliga"): "AUT_1_bundesliga",
        ("austria", "2liga"): "AUT_2_2-liga",
        ("champions-league", "championsleague"): "UEFA_1_champions-league",
        ("euro", "europeanchampionship"): "UEFA_1_european-championship",
        ("world", "worldcup"): "FIFA_1_world-cup",
        ("south-america", "copalibertadores"): "CONMEBOL_1_copa-libertadores",
    }
    scoped_value = scoped.get((group, token))
    if scoped_value:
        return scoped_value

    # OpenFootball publishes country-prefixed labels such as "Algeria | Ligue 1"
    # and "Albania Super League". Strip the season and longest-match the country
    # so all seasons and sources use the same country-scoped competition key.
    cleaned = _competition_cleaned(name)
    cleaned_ascii = cleaned.casefold()
    for country, code in sorted(COUNTRY_CODES.items(), key=lambda item: len(item[0]), reverse=True):
        country_ascii = _competition_cleaned(country).casefold()
        if cleaned_ascii.startswith(country_ascii):
            remainder = cleaned[len(country):].lstrip(" |-:")
            slug = re.sub(r"[^a-z0-9]+", "-", remainder.casefold()).strip("-")
            if slug:
                return f"{code}_{slug}"
    return name.strip()


def _score_pair(score: Any, key: str) -> tuple[Any, Any] | None:
    if not isinstance(score, dict):
        return None
    pair = score.get(key)
    if not isinstance(pair, list) or len(pair) != 2:
        return None
    try:
        values = [int(v) for v in pair]
    except (TypeError, ValueError):
        return None
    if any(v < 0 for v in values):
        return None
    return values[0], values[1]


def parse_dataset(path: Path, source_id: str = "openfootball/football.json", source_url: str | None = None,
                  competition_scope: str | None = None) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise ValueError(f"{path}: expected a football.json object with a matches array")
    source_competition = str(payload.get("name") or path.parent.name or path.stem).strip()
    competition = canonical_competition(source_competition, source_id, competition_scope)
    source_url = source_url or f"https://github.com/{source_id}"
    rows = []
    for index, match in enumerate(payload["matches"]):
        if not isinstance(match, dict):
            continue
        date = str(match.get("date") or "").strip()
        home = str(match.get("team1") or match.get("home_team") or "").strip()
        away = str(match.get("team2") or match.get("away_team") or "").strip()
        if not date or not home or not away:
            continue
        score = match.get("score") or {}
        ft = _score_pair(score, "ft")
        ht = _score_pair(score, "ht")
        row = {field: "" for field in FIELDS}
        row.update({
            "date": date,
            "competition": competition,
            "source_competition": source_competition,
            "home_team": home,
            "away_team": away,
            "home_goals": ft[0] if ft else "",
            "away_goals": ft[1] if ft else "",
            "half_time_home_goals": ht[0] if ht else "",
            "half_time_away_goals": ht[1] if ht else "",
            "source_id": source_id,
            "source_url": source_url,
            "source_license": "CC0-1.0",
            "source_file": path.as_posix(),
            "source_match_id": str(match.get("id") or f"{path.name}:{index}"),
        })
        rows.append(row)
    return rows



def parse_football_txt(path: Path, source_id: str = "openfootball/world",
                       competition_scope: str | None = None) -> list[dict[str, Any]]:
    """Parse OpenFootball Football.TXT match lines conservatively.

    Supports observed weekday/month/day lines, optional explicit years, and DD.MM. lines.
    Season year is resolved from the file's explicit Date header. Ambiguous
    dates, malformed scores and fixtures without a date are not guessed.
    """
    text = path.read_text(encoding="utf-8-sig")
    header = re.search(
        r"^#\s*Date\s+.+?\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/?\s*(\d{1,2})\s+(\d{4})"
        r".+?\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/?\s*(\d{1,2})\s+(\d{4})",
        text, re.IGNORECASE | re.MULTILINE,
    )
    if not header:
        raise ValueError(f"{path}: no explicit Football.TXT Date range header")
    from datetime import datetime
    start_date = datetime.strptime(" ".join(header.group(i) for i in (1, 2, 3)), "%b %d %Y").date()
    end_date = datetime.strptime(" ".join(header.group(i) for i in (4, 5, 6)), "%b %d %Y").date()
    if end_date < start_date:
        raise ValueError(f"{path}: invalid Football.TXT Date range")
    lower, upper = start_date.year, end_date.year
    title = re.search(r"^=\s*(.+?)\s*$", text, re.MULTILINE)
    source_competition = title.group(1).strip() if title else path.parent.name
    competition = canonical_competition(source_competition, source_id, competition_scope)
    source_url = f"https://github.com/{source_id}"
    rows = []
    current_date = None
    date_re = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})\.\s*$")
    text_date_re = re.compile(
        r"^\s*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:day)?[,]?\s+)?"
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2})(?:,?\s+(\d{4}))?\s*$",
        re.IGNORECASE,
    )
    reverse_text_date_re = re.compile(
        r"^\s*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:day)?[,]?\s+)?"
        r"(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[,]?(?:\s+(\d{4}))?\s*$",
        re.IGNORECASE,
    )
    match_re = re.compile(
        r"^\s*(?:\d{1,2}:\d{2}\s+)?(.+?)\s+v\s+(.+?)"
        r"(?:\s+(\d+)\s*-\s*(\d+)(?:\s+\((\d+)\s*-\s*(\d+)\))?)?\s*$"
    )
    for line_no, line in enumerate(text.splitlines(), 1):
        dm = date_re.match(line)
        tm = text_date_re.match(line)
        rtm = reverse_text_date_re.match(line)
        if dm or tm or rtm:
            explicit_year = None
            if dm:
                day, month = int(dm.group(1)), int(dm.group(2))
            elif tm:
                from datetime import datetime
                month = datetime.strptime(tm.group(1)[:3].title(), "%b").month
                day = int(tm.group(2))
                explicit_year = int(tm.group(3)) if tm.group(3) else None
            else:
                from datetime import datetime
                day = int(rtm.group(1))
                month = datetime.strptime(rtm.group(2)[:3].title(), "%b").month
                explicit_year = int(rtm.group(3)) if rtm.group(3) else None
            candidates = []
            years = [explicit_year] if explicit_year is not None else range(lower, upper + 1)
            for year in years:
                try:
                    candidate = date(year, month, day)
                except ValueError:
                    continue
                if start_date <= candidate <= end_date:
                    candidates.append(candidate)
            # A year written on the source line is authoritative. Otherwise,
            # resolve against the explicit file range and chronological order.
            anchor = date.fromisoformat(current_date) if current_date else start_date
            later = [d for d in candidates if d >= anchor]
            current_date = later[0].isoformat() if later else None
            continue
        if not current_date or " v " not in line:
            continue
        mm = match_re.match(line)
        if not mm:
            continue
        home, away = mm.group(1).strip(), mm.group(2).strip()
        if not home or not away:
            continue
        row = {field: "" for field in FIELDS}
        row.update({
            "date": current_date, "competition": competition,
            "source_competition": source_competition, "home_team": home, "away_team": away,
            "home_goals": int(mm.group(3)) if mm.group(3) is not None else "",
            "away_goals": int(mm.group(4)) if mm.group(4) is not None else "",
            "half_time_home_goals": int(mm.group(5)) if mm.group(5) is not None else "",
            "half_time_away_goals": int(mm.group(6)) if mm.group(6) is not None else "",
            "source_id": source_id, "source_url": source_url,
            "source_license": "CC0-1.0", "source_file": path.as_posix(),
            "source_match_id": f"{path.as_posix()}:{line_no}",
        })
        rows.append(row)
    if not rows:
        raise ValueError(f"{path}: no safely parsed dated fixture rows")
    return rows


def import_tree(root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    files = sorted(list(root.rglob("*.json")) + list(root.rglob("*.txt")))
    json_files = [p for p in files if p.suffix.lower() == ".json"]
    rows: list[dict[str, Any]] = []
    rejected = []
    for path in files:
        try:
            relative = path.relative_to(root)
            source_group = relative.parts[0].lower() if len(relative.parts) > 1 else ""
            source_id = ("openfootball/football.json" if source_group == "football-json" else
                         f"openfootball/{source_group}" if source_group in {
                             "england", "world", "europe", "espana", "italy",
                             "south-america", "internationals", "champions-league",
                             "euro", "austria"
                         } else "openfootball/football.json")
            competition_scope = (
                relative.parts[1].lower()
                if source_group == "football-json" and len(relative.parts) > 2
                else source_group
            )
            if path.suffix.lower() == ".json":
                source_url = f"https://github.com/{source_id}"
                rows.extend(parse_dataset(
                    path, source_id=source_id, source_url=source_url,
                    competition_scope=competition_scope,
                ))
            else:
                rows.extend(parse_football_txt(
                    path, source_id=source_id, competition_scope=competition_scope,
                ))
        except (ValueError, json.JSONDecodeError) as exc:
            rejected.append({"file": path.as_posix(), "reason": str(exc)})
    # Deduplicate by exact source match identity; do not merge ambiguous fixtures.
    seen = set()
    unique = []
    duplicates = 0
    for row in rows:
        # Deduplicate within the same source file only. Cross-source copies
        # must reach merge_event_csv so complementary observed labels can combine
        # and disagreements can be quarantined with provenance.
        key = (row["date"], row["competition"].casefold(),
               row["home_team"].casefold(), row["away_team"].casefold(),
               row["source_id"], row["source_file"])
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(row)
    competition_aliases: dict[str, set[str]] = {}
    for row in unique:
        original = row.get("source_competition", "")
        if original and original != row["competition"]:
            competition_aliases.setdefault(row["competition"], set()).add(original)
    coverage = {
        "source": "OpenFootball CC0 JSON and Football.TXT across the registered 11-repository snapshot",
        "source_ids": sorted({r["source_id"] for r in unique}),
        "license": "CC0-1.0",
        "files_discovered": len(files),
        "json_files_discovered": len(json_files),
        "football_txt_files_discovered": len(files) - len(json_files),
        "files_rejected": rejected,
        "rows_imported": len(unique),
        "duplicate_rows_skipped": duplicates,
        "competitions": sorted({r["competition"] for r in unique}),
        "competition_count": len({r["competition"] for r in unique}),
        "competition_aliases": {
            canonical: sorted(names) for canonical, names in sorted(competition_aliases.items())
        },
        "labels": {
            key: sum(1 for row in unique if row[key] != "")
            for key in ("home_goals", "half_time_home_goals", "home_corners",
                        "home_cards", "first5_goal")
        },
        "important_limit": (
            "OpenFootball fixture/results data does not supply corner, card or first-five "
            "event labels. Half-time goals are imported only when explicitly present."
        ),
    }
    return unique, coverage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("data/openfootball-cc0.csv"))
    parser.add_argument("--coverage", type=Path, default=Path("data/openfootball-cc0-coverage.json"))
    args = parser.parse_args()
    rows, coverage = import_tree(args.input_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    args.coverage.parent.mkdir(parents=True, exist_ok=True)
    args.coverage.write_text(json.dumps(coverage, indent=2), encoding="utf-8")
    print(json.dumps(coverage, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
