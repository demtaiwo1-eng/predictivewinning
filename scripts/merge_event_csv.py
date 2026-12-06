"""Merge independently sourced historical event CSVs without inventing missing labels."""
from __future__ import annotations
import argparse, csv
from pathlib import Path

FIELDS=["date","competition","home_team","away_team","home_corners","away_corners",
        "home_cards","away_cards","half_time_home_goals","half_time_away_goals","first5_goal"]

def merge(paths):
    matches={}
    for path in paths:
        with Path(path).open(newline="",encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                key=(row.get("date",""),row.get("competition",""),row.get("home_team",""),row.get("away_team",""))
                if not all(key): continue
                target=matches.setdefault(key,{k:"" for k in FIELDS})
                for field in FIELDS:
                    value=row.get(field,"")
                    if value not in ("",None):
                        if target[field] not in ("",None) and target[field] != value:
                            raise ValueError(f"Conflicting labels for {key} field {field}: {target[field]} vs {value}")
                        target[field]=value
    return [matches[k] for k in sorted(matches)]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",action="append",required=True)
    p.add_argument("--output",default="data/combined-event-history.csv")
    a=p.parse_args()
    rows=merge(a.input)
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("w",newline="",encoding="utf-8") as stream:
        w=csv.DictWriter(stream,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    print({"matches":len(rows),"competitions":len({r["competition"] for r in rows}),
           "first5_labels":sum(r["first5_goal"]!="" for r in rows),
           "corner_labels":sum(r["home_corners"]!="" and r["away_corners"]!="" for r in rows),
           "card_labels":sum(r["home_cards"]!="" and r["away_cards"]!="" for r in rows),
           "half_time_labels":sum(r["half_time_home_goals"]!="" and r["half_time_away_goals"]!="" for r in rows)})
if __name__=="__main__": main()
