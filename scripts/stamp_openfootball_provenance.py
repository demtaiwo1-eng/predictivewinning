#!/usr/bin/env python3
"""Attach and validate immutable per-source provenance for OpenFootball rows."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
EXCLUDED_LABELS = ("home_corners", "away_corners", "home_cards", "away_cards", "first5_goal")

def stamp(input_csv: Path, output_csv: Path, provenance_path: Path, registry_path: Path, as_of_date: date | None = None) -> dict:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    allowed = registry.get("sources", {})
    if not allowed:
        raise ValueError("Goal-results registry has no eligible sources")
    for source_id, source in allowed.items():
        item = provenance.get(source_id)
        if not item:
            raise ValueError(f"Missing immutable snapshot provenance for {source_id}")
        commit = str(item.get("commit_sha", "")).lower()
        digest = str(item.get("archive_sha256", "")).lower()
        if not HEX40.fullmatch(commit):
            raise ValueError(f"Invalid pinned commit SHA for {source_id}")
        if not HEX64.fullmatch(digest):
            raise ValueError(f"Invalid archive SHA-256 for {source_id}")
        if item.get("repository") != source.get("repository"):
            raise ValueError(f"Repository mismatch for {source_id}")
        if item.get("license") != source.get("license") or source.get("license") != "CC0-1.0":
            raise ValueError(f"License mismatch for {source_id}")
        archive_path = Path(str(item.get("archive_path", "")))
        if not archive_path.is_file():
            raise ValueError(f"Downloaded archive is missing for {source_id}")
        actual_digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        if actual_digest != digest:
            raise ValueError(f"Archive checksum mismatch for {source_id}")
    as_of_date = as_of_date or datetime.now(timezone.utc).date()
    fields = None
    rows = []
    future_rows_quarantined = 0
    future_row_examples = []
    with input_csv.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        fields = list(reader.fieldnames or [])
        for row in reader:
            source_id = row.get("source_id", "")
            if source_id not in allowed:
                raise ValueError(f"Unregistered source row: {source_id!r}")
            try:
                match_date = date.fromisoformat(str(row.get("date", "")))
            except ValueError as exc:
                raise ValueError(f"Invalid or missing ISO match date for {source_id}") from exc
            if match_date > as_of_date:
                future_rows_quarantined += 1
                if len(future_row_examples) < 20:
                    future_row_examples.append({
                        "date": row.get("date", ""),
                        "competition": row.get("competition", ""),
                        "home_team": row.get("home_team", ""),
                        "away_team": row.get("away_team", ""),
                        "source_id": source_id,
                        "source_file": row.get("source_file", ""),
                        "source_match_id": row.get("source_match_id", ""),
                    })
                continue
            item = provenance[source_id]
            source = allowed[source_id]
            if row.get("source_license") != source["license"]:
                raise ValueError(f"Row license does not match registry: {source_id}")
            if row.get("source_url") != source["repository"]:
                raise ValueError(f"Row repository URL does not match registry: {source_id}")
            if not row.get("source_file") or not row.get("source_match_id"):
                raise ValueError(f"Fixture provenance missing for {source_id}")
            for field in EXCLUDED_LABELS:
                if row.get(field, "") not in ("", None):
                    raise ValueError(f"Disallowed event label {field} present in goal-results row")
            row["source_commit_sha"] = item["commit_sha"].lower()
            row["source_archive_sha256"] = item["archive_sha256"].lower()
            rows.append(row)
    for field in ("source_commit_sha", "source_archive_sha256"):
        if field not in fields:
            fields.append(field)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "status": "passed",
        "rows": len(rows),
        "as_of_date_utc": as_of_date.isoformat(),
        "future_rows_quarantined": future_rows_quarantined,
        "future_row_examples": future_row_examples,
        "source_snapshots": provenance,
        "row_provenance_fields": ["source_id", "source_url", "source_license", "source_file", "source_match_id", "source_commit_sha", "source_archive_sha256"],
        "event_markets_excluded": list(EXCLUDED_LABELS),
    }
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=Path("docs/goal-results-cc0-source-registry.json"))
    parser.add_argument("--as-of-date", type=date.fromisoformat, help="UTC date cutoff; later fixture rows are quarantined")
    parser.add_argument("--report", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    report = stamp(args.input, args.output, args.provenance, args.registry, args.as_of_date)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
