"""Build time-windowed, pre-match shortlist slips from a verified fixture snapshot.

Input is a JSON snapshot created from permitted public data. This tool never logs in,
places bets, fabricates SportyBet booking codes, or treats missing prices as predictions.
"""
from __future__ import annotations

import argparse
import itertools
import json
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Africa/Lagos")
WINDOWS = (("by_1730", time(17, 30)), ("by_1800", time(18, 0)))


def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"kickoff must include timezone offset: {value}")
    return dt.astimezone(TZ)


def candidate_rows(snapshot: dict, now: datetime) -> list[dict]:
    captured = datetime.fromisoformat(snapshot["captured_at"].replace("Z", "+00:00"))
    if captured.tzinfo is None:
        raise ValueError("captured_at must include timezone offset")
    age = (now.astimezone(TZ) - captured.astimezone(TZ)).total_seconds()
    if age < -60 or age > 15 * 60:
        raise ValueError("fixture/odds snapshot is not fresh (maximum age: 15 minutes)")
    rows = []
    for fixture in snapshot.get("fixtures", []):
        kickoff = parse_dt(fixture["kickoff"])
        if kickoff <= now.astimezone(TZ) or fixture.get("status", "upcoming").lower() not in {"upcoming", "scheduled"}:
            continue
        for market in fixture.get("markets", []):
            try:
                odds = float(market["odds"])
                probability = float(market["probability"])
            except (KeyError, TypeError, ValueError):
                continue
            if odds <= 1 or not 0 < probability < 1:
                continue
            implied = 1 / odds
            edge = probability - implied
            ev = probability * odds - 1
            if ev <= 0:
                continue
            rows.append({
                "fixture_id": str(fixture["id"]),
                "match": f'{fixture["home"]} vs {fixture["away"]}',
                "kickoff": kickoff.isoformat(),
                "market": str(market["market"]),
                "selection": str(market["selection"]),
                "odds": round(odds, 3),
                "model_probability": round(probability, 4),
                "implied_probability": round(implied, 4),
                "estimated_ev": round(ev, 4),
                "edge": round(edge, 4),
                "source": market.get("source") or snapshot.get("source_url"),
            })
    return rows


def make_pair_tickets(rows: list[dict], limit: int = 2) -> list[dict]:
    """Return up to two 2-leg proposals, never using two markets from one fixture."""
    pairs = []
    for left, right in itertools.combinations(rows, 2):
        if left["fixture_id"] == right["fixture_id"]:
            continue
        combined = left["odds"] * right["odds"]
        # Conservative ranking: reward estimated edge, penalise extreme odds.
        score = left["edge"] + right["edge"] - 0.015 * max(0, combined - 4)
        pairs.append((score, left, right, combined))
    pairs.sort(key=lambda x: x[0], reverse=True)
    chosen, used = [], set()
    for score, left, right, combined in pairs:
        signature = frozenset((left["fixture_id"], right["fixture_id"]))
        if signature in used:
            continue
        used.add(signature)
        chosen.append({
            "proposal": len(chosen) + 1,
            "legs": [left, right],
            "combined_decimal_odds": round(combined, 3),
            "ranking_score": round(score, 4),
            "sportybet_booking_code": None,
            "booking_code_status": "Not generated; add these verified selections to SportyBet to obtain its code.",
        })
        if len(chosen) >= limit:
            break
    return chosen


def build_report(snapshot: dict, now: datetime) -> dict:
    rows = candidate_rows(snapshot, now)
    output = {
        "generated_at": now.astimezone(TZ).isoformat(),
        "timezone": "Africa/Lagos",
        "source_url": snapshot.get("source_url"),
        "snapshot_captured_at": snapshot.get("captured_at"),
        "windows": {},
        "limitations": [
            "Proposals are not booking codes and are not bets.",
            "Probabilities must come from a validated, calibrated model; do not enter guessed probabilities.",
            "Prices and fixture status must be rechecked on SportyBet immediately before use.",
            "Accumulator legs may be correlated; combined odds are arithmetic, not a win probability.",
        ],
    }
    for key, cutoff in WINDOWS:
        eligible = [
            row for row in rows
            if parse_dt(row["kickoff"]).date() == now.astimezone(TZ).date()
            and parse_dt(row["kickoff"]).timetz().replace(tzinfo=None) <= cutoff
        ]
        eligible.sort(key=lambda r: (r["edge"], r["estimated_ev"]), reverse=True)
        output["windows"][key] = {
            "cutoff_local": cutoff.strftime("%H:%M"),
            "eligible_selections": len(eligible),
            "proposals": make_pair_tickets(eligible, limit=2),
            "status": "ready_for_manual_review" if len(make_pair_tickets(eligible, limit=2)) else "insufficient_verified_pre_match_data",
        }
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/fixtures_snapshot.json")
    parser.add_argument("--output", default="data/kickoff_shortlist.json")
    parser.add_argument("--now", help="ISO datetime with timezone; defaults to current Africa/Lagos time")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.input).read_text(encoding="utf-8"))
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(TZ)
    if now.tzinfo is None:
        raise SystemExit("--now must include timezone offset")
    report = build_report(snapshot, now)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
