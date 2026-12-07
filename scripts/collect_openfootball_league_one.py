#!/usr/bin/env python3
"""Collect completed EFL League One score records from the CC0 OpenFootball dataset.

Only final/half-time goals are read. No cards, corners, odds, or inferred labels.
The source licence is CC0-1.0; see docs/openfootball-cc0-license.json.
"""
from __future__ import annotations
import argparse, csv, json, urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

BASE = "https://raw.githubusercontent.com/openfootball/football.json/master"
SEASONS = ("2010-11","2011-12","2012-13","2013-14","2014-15","2015-16",
           "2018-19","2019-20","2020-21","2024-25","2025-26")
COMPETITION = "ENG_3_league-one"

def _get_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent":"PredictiveWinning-CC0-collector/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))

def _score(match):
    score = match.get("score")
    if isinstance(score, dict):
        ft = score.get("ft")
        ht = score.get("ht")
    elif isinstance(score, list):
        ft, ht = score, None
    else:
        return None, None
    def pair(value):
        if not isinstance(value, list) or len(value) != 2: return None
        if any(not isinstance(x, int) or x < 0 for x in value): return None
        return value
    return pair(ft), pair(ht)

def collect(seasons=SEASONS, today=None, fetch=_get_json, min_records=200):
    today = today or date.today()
    rows, seen, season_counts, source_files = [], set(), {}, []
    rejected = {"missing_final_score":0,"invalid_date":0,"future_or_unplayed":0,"duplicate":0}
    for season in seasons:
        url=f"{BASE}/{season}/en.3.json"
        payload=fetch(url)
        if payload.get("name") != f"English League One {season.replace('-', '/')}" and "League One" not in str(payload.get("name","")):
            raise ValueError(f"Unexpected competition payload for {season}: {payload.get('name')!r}")
        count=0
        for match in payload.get("matches",[]):
            try: match_date=date.fromisoformat(str(match["date"]))
            except (KeyError,ValueError): rejected["invalid_date"]+=1; continue
            ft,ht=_score(match)
            if ft is None: rejected["missing_final_score"]+=1; continue
            if match_date > today: rejected["future_or_unplayed"]+=1; continue
            home=str(match.get("team1","")).strip(); away=str(match.get("team2","")).strip()
            if not home or not away or home.casefold()==away.casefold():
                rejected["invalid_date"]+=1; continue
            key=(match_date.isoformat(),home.casefold(),away.casefold())
            if key in seen: rejected["duplicate"]+=1; continue
            seen.add(key)
            rows.append({"date":match_date.isoformat(),"competition":COMPETITION,
                         "home_team":home,"away_team":away,"home_goals":ft[0],"away_goals":ft[1],
                         "half_time_home_goals":ht[0] if ht else "",
                         "half_time_away_goals":ht[1] if ht else "",
                         "source_id":"openfootball-football-json","source_url":url,
                         "license":"CC0-1.0"})
            count+=1
        season_counts[season]=count
        source_files.append(url)
    rows.sort(key=lambda r:(r["date"],r["home_team"],r["away_team"]))
    if len(rows)<min_records: raise ValueError(f"Only {len(rows)} completed unique matches; need at least {min_records}.")
    return rows,{"source":"OpenFootball football.json","competition":COMPETITION,"license":"CC0-1.0",
        "license_evidence_url":"https://github.com/openfootball/football.json/blob/master/LICENSE.md",
        "dataset_url":"https://github.com/openfootball/football.json",
        "seasons":list(seasons),"source_files":source_files,"season_match_counts":season_counts,
        "record_count":len(rows),"first_match_date":rows[0]["date"],"last_match_date":rows[-1]["date"],
        "age_days":(today-date.fromisoformat(rows[-1]["date"])).days,
        "collected_at_utc":datetime.now(timezone.utc).isoformat(),"rejected":rejected,
        "labels_included":["full_time_home_goals","full_time_away_goals","half_time_home_goals_if_published","half_time_away_goals_if_published"],
        "labels_excluded":["cards","corners","xG","bookmaker_odds"],
        "data_policy":"CC0 public-domain results; no approval letter or API key required. Verify source attribution and licence before each use."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",default="data/openfootball-league-one.csv")
    p.add_argument("--metadata",default="data/openfootball-league-one-metadata.json")
    args=p.parse_args()
    rows,meta=collect()
    Path(args.output).parent.mkdir(parents=True,exist_ok=True)
    with open(args.output,"w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    Path(args.metadata).write_text(json.dumps(meta,indent=2),encoding="utf-8")
    print(json.dumps({k:meta[k] for k in ("record_count","first_match_date","last_match_date","age_days","season_match_counts")},indent=2))
if __name__=="__main__": main()
