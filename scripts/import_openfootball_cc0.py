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
from datetime import date
from pathlib import Path
from typing import Any

FIELDS = [
    "date", "competition", "home_team", "away_team",
    "home_goals", "away_goals",
    "half_time_home_goals", "half_time_away_goals",
    "home_corners", "away_corners", "home_cards", "away_cards",
    "first5_goal", "source_id", "source_url", "source_license",
    "source_file", "source_match_id",
]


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


def parse_dataset(path: Path, source_id: str = "openfootball/football.json", source_url: str | None = None) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise ValueError(f"{path}: expected a football.json object with a matches array")
    competition = str(payload.get("name") or path.parent.name or path.stem).strip()
    source_url = source_url or ("https://github.com/openfootball/england" if source_id == "openfootball/england" else "https://github.com/openfootball/world" if source_id == "openfootball/world" else "https://github.com/openfootball/football.json")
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



def parse_football_txt(path: Path, source_id: str = "openfootball/world") -> list[dict[str, Any]]:
    """Parse OpenFootball Football.TXT match lines conservatively.

    Expected observed form: DD.MM. then HH:MM Home v Away 2-1 (1-0).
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
    competition = title.group(1).strip() if title else path.parent.name
    source_url = "https://github.com/openfootball/england" if source_id == "openfootball/england" else "https://github.com/openfootball/world"
    rows = []
    current_date = None
    date_re = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})\.\s*$")
    text_date_re = re.compile(
        r"^\s*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:day)?[,]?\s+)?"
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(\d{1,2})[,]?\s*$",
        re.IGNORECASE,
    )
    reverse_text_date_re = re.compile(
        r"^\s*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:day)?[,]?\s+)?"
        r"(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[,]?\s*$",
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
            if dm:
                day, month = int(dm.group(1)), int(dm.group(2))
            elif tm:
                from datetime import datetime
                month = datetime.strptime(tm.group(1)[:3].title(), "%b").month
                day = int(tm.group(2))
            else:
                from datetime import datetime
                day = int(rtm.group(1))
                month = datetime.strptime(rtm.group(2)[:3].title(), "%b").month
            candidates = []
            for year in range(lower, upper + 1):
                try:
                    candidate = date(year, month, day)
                except ValueError:
                    continue
                # The explicit source date range is authoritative. A season
                # spanning two calendar years must not leave both years
                # eligible for a month/day that occurs in only one year.
                if start_date <= candidate <= end_date:
                    candidates.append(candidate)
            if len(candidates) == 1:
                current_date = candidates[0].isoformat()
            elif len(candidates) > 1:
                # If the source range genuinely spans repeated occurrences,
                # retain only a unique chronological candidate.
                later = [d for d in candidates if current_date is not None and d.isoformat() >= current_date]
                current_date = later[0].isoformat() if later else None
            else:
                current_date = None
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
            "home_team": home, "away_team": away,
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
            source_id = ("openfootball/england" if source_group == "england" else
                         "openfootball/world" if source_group == "world" else
                         "openfootball/football.json")
            if path.suffix.lower() == ".json":
                source_url = ("https://github.com/openfootball/england" if source_id == "openfootball/england" else
                              "https://github.com/openfootball/world" if source_id == "openfootball/world" else
                              "https://github.com/openfootball/football.json")
                rows.extend(parse_dataset(path, source_id=source_id, source_url=source_url))
            else:
                rows.extend(parse_football_txt(path, source_id=source_id))
        except (ValueError, json.JSONDecodeError) as exc:
            rejected.append({"file": path.as_posix(), "reason": str(exc)})
    # Deduplicate by exact source match identity; do not merge ambiguous fixtures.
    seen = set()
    unique = []
    duplicates = 0
    for row in rows:
        key = (row["date"], row["competition"].casefold(),
               row["home_team"].casefold(), row["away_team"].casefold())
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(row)
    coverage = {
        "source": "OpenFootball CC0 JSON, World Football.TXT and England Football.TXT",
        "source_ids": sorted({r["source_id"] for r in unique}),
        "license": "CC0-1.0",
        "files_discovered": len(files),
        "json_files_discovered": len(json_files),
        "football_txt_files_discovered": len(files) - len(json_files),
        "files_rejected": rejected,
        "rows_imported": len(unique),
        "duplicate_rows_skipped": duplicates,
        "competitions": sorted({r["competition"] for r in unique}),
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
