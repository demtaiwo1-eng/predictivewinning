#!/usr/bin/env python3
"""Collect English League One completed scores from OpenFootball's CC0 dataset."""
from __future__ import annotations
import argparse,csv,json,re,urllib.request
from datetime import date,datetime,timezone
from pathlib import Path

URL="https://raw.githubusercontent.com/openfootball/england/master/2025-26/3-league1.txt"
COMPETITION="ENG_3_league-one"
DATE_RE=re.compile(r"^\s{2,}(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$")
MATCH_RE=re.compile(r"^\s*(?:\d{2}:\d{2}\s+)?(.+?)\s+v\s+(.+?)\s+(\d+)-(\d+)(?:\s+\((\d+)-(\d+)\))?\s*$")
MONTHS={m:i for i,m in enumerate(("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"),1)}

def fetch_text(url=URL):
    req=urllib.request.Request(url,headers={"User-Agent":"PredictiveWinning-CC0-collector/1.0"})
    with urllib.request.urlopen(req,timeout=30) as response:
        return response.read().decode("utf-8")

def parse_results(text, today=None, min_records=200):
    today=today or date.today()
    rows=[]; seen=set(); current_date=None; previous_month=None; year=2025
    rejected={"unplayed_or_postponed":0,"invalid":0,"duplicate":0,"future":0}
    for line in text.splitlines():
        dm=DATE_RE.match(line)
        if dm:
            month=MONTHS[dm.group(1)]; day=int(dm.group(2))
            if dm.group(3): year=int(dm.group(3))
            elif previous_month is not None and month < previous_month: year+=1
            previous_month=month
            try: current_date=date(year,month,day)
            except ValueError: current_date=None; rejected["invalid"]+=1
            continue
        mm=MATCH_RE.match(line)
        if not mm: continue
        if current_date is None: rejected["invalid"]+=1; continue
        home,away=mm.group(1).strip(),mm.group(2).strip()
        hg,ag=int(mm.group(3)),int(mm.group(4))
        ht_h,ht_a=mm.group(5),mm.group(6)
        if not home or not away or home.casefold()==away.casefold():
            rejected["invalid"]+=1; continue
        if current_date>today: rejected["future"]+=1; continue
        key=(current_date.isoformat(),home.casefold(),away.casefold())
        if key in seen: rejected["duplicate"]+=1; continue
        seen.add(key)
        rows.append({"date":current_date.isoformat(),"competition":COMPETITION,
          "home_team":home,"away_team":away,"home_goals":hg,"away_goals":ag,
          "half_time_home_goals":ht_h or "","half_time_away_goals":ht_a or "",
          "source_id":"openfootball-england","source_url":URL,"license":"CC0-1.0"})
    rows.sort(key=lambda r:(r["date"],r["home_team"],r["away_team"]))
    if len(rows)<min_records:
        raise ValueError(f"Only {len(rows)} completed unique matches; need at least {min_records}.")
    return rows,rejected

def collect(today=None,fetch=fetch_text,min_records=200):
    raw=fetch()
    rows,rejected=parse_results(raw,today=today,min_records=min_records)
    last=date.fromisoformat(rows[-1]["date"])
    meta={"source":"OpenFootball england","competition":COMPETITION,"season":"2025/26",
      "license":"CC0-1.0","license_evidence_url":"https://github.com/openfootball/england/blob/master/LICENSE.md",
      "dataset_url":URL,"record_count":len(rows),"first_match_date":rows[0]["date"],
      "last_match_date":rows[-1]["date"],"age_days":((today or date.today())-last).days,
      "collected_at_utc":datetime.now(timezone.utc).isoformat(),"rejected":rejected,
      "labels_included":["full_time_home_goals","full_time_away_goals","half_time_scores_when_published"],
      "labels_excluded":["cards","corners","xG","bookmaker_odds"],
      "data_policy":"CC0 public-domain scores; no approval letter or API key required."}
    return rows,meta

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",default="data/openfootball-league-one.csv")
    p.add_argument("--metadata",default="data/openfootball-league-one-metadata.json")
    args=p.parse_args()
    rows,meta=collect()
    Path(args.output).parent.mkdir(parents=True,exist_ok=True)
    with open(args.output,"w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    Path(args.metadata).write_text(json.dumps(meta,indent=2),encoding="utf-8")
    print(json.dumps(meta,indent=2))
if __name__=="__main__":main()
