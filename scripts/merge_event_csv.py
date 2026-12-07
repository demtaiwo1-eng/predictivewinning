"""Merge independently sourced historical event CSVs without inventing labels.

Conflicting observed values fail by default. An explicit exclude policy can
quarantine only the conflicting field for a duplicated match and write an audit
report; it never chooses one source's value silently.
"""
from __future__ import annotations
import argparse, csv, json
from pathlib import Path

FIELDS=["date","competition","home_team","away_team","home_corners","away_corners",
        "home_cards","away_cards","half_time_home_goals","half_time_away_goals","first5_goal"]


def merge(paths, conflict_policy="raise", conflict_report=None):
    if conflict_policy not in {"raise", "exclude"}:
        raise ValueError("conflict_policy must be 'raise' or 'exclude'")
    matches={}
    conflicted_fields={}
    conflicts=[]
    for path in paths:
        source=Path(path).name
        with Path(path).open(newline="",encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                key=(row.get("date",""),row.get("competition",""),row.get("home_team",""),row.get("away_team",""))
                if not all(key): continue
                target=matches.setdefault(key,{k:"" for k in FIELDS})
                blocked=conflicted_fields.setdefault(key,set())
                for field in FIELDS:
                    value=row.get(field,"")
                    if value in ("",None) or field in blocked: continue
                    if target[field] not in ("",None) and target[field] != value:
                        conflict={
                            "date":key[0],"competition":key[1],"home_team":key[2],
                            "away_team":key[3],"field":field,
                            "existing_value":target[field],"conflicting_value":value,
                            "incoming_source":source,
                        }
                        if conflict_policy=="raise":
                            raise ValueError(
                                f"Conflicting labels for {key} field {field}: {target[field]} vs {value}"
                            )
                        conflicts.append(conflict)
                        target[field]=""
                        blocked.add(field)
                    else:
                        target[field]=value
    if conflict_report is not None:
        conflict_report.extend(conflicts)
    return [matches[k] for k in sorted(matches)]


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",action="append",required=True)
    p.add_argument("--output",default="data/combined-event-history.csv")
    p.add_argument("--conflict-policy",choices=("raise","exclude"),default="raise")
    p.add_argument("--conflict-report")
    a=p.parse_args()
    conflicts=[]
    rows=merge(a.input,conflict_policy=a.conflict_policy,conflict_report=conflicts)
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("w",newline="",encoding="utf-8") as stream:
        w=csv.DictWriter(stream,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    if a.conflict_report:
        report=Path(a.conflict_report); report.parent.mkdir(parents=True,exist_ok=True)
        report.write_text(json.dumps({
            "policy":a.conflict_policy,"conflict_count":len(conflicts),
            "conflicting_fields_by_name":{field:sum(x["field"]==field for x in conflicts) for field in FIELDS},
            "conflicts":conflicts,
        },indent=2),encoding="utf-8")
    print({"matches":len(rows),"competitions":len({r["competition"] for r in rows}),
           "first5_labels":sum(r["first5_goal"]!="" for r in rows),
           "corner_labels":sum(r["home_corners"]!="" and r["away_corners"]!="" for r in rows),
           "card_labels":sum(r["home_cards"]!="" and r["away_cards"]!="" for r in rows),
           "half_time_labels":sum(r["half_time_home_goals"]!="" and r["half_time_away_goals"]!="" for r in rows),
           "excluded_conflicting_fields":len(conflicts),
           "conflict_policy":a.conflict_policy})
if __name__=="__main__": main()
