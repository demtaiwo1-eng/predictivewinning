"""Merge historical event labels while preserving field-level source lineage.

Rows are joined on a conservative canonical match identity (ISO-like date text,
case/whitespace-normalized competition and team names). Conflicting observed
labels fail by default; optional exclusion quarantines only the disputed field.
The provenance sidecar records every source contributing each retained label.
"""
from __future__ import annotations
import argparse, csv, json, re
from pathlib import Path

FIELDS=["date","competition","home_team","away_team","home_corners","away_corners",
        "home_cards","away_cards","half_time_home_goals","half_time_away_goals","first5_goal"]
LABEL_FIELDS=FIELDS[4:]


def _identity(value):
    return re.sub(r"\\s+", " ", str(value or "").strip()).casefold()


def _match_key(row):
    return tuple(_identity(row.get(k, "")) for k in FIELDS[:4])


def merge(paths, conflict_policy="raise", conflict_report=None, provenance_report=None):
    if conflict_policy not in {"raise", "exclude"}:
        raise ValueError("conflict_policy must be 'raise' or 'exclude'")
    matches={}
    conflicted_fields={}
    conflicts=[]
    provenance={}
    for path in paths:
        source=Path(path).name
        with Path(path).open(newline="",encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                key=_match_key(row)
                if not all(key): continue
                target=matches.setdefault(key,{k:(row.get(k,"") or "").strip() for k in FIELDS[:4]} | {k:"" for k in LABEL_FIELDS})
                blocked=conflicted_fields.setdefault(key,set())
                lineage=provenance.setdefault(key,{field:[] for field in LABEL_FIELDS})
                for field in LABEL_FIELDS:
                    value=(row.get(field,"") or "").strip()
                    if value in ("",None) or field in blocked: continue
                    if target[field] not in ("",None) and target[field] != value:
                        conflict={
                            "date":target["date"],"competition":target["competition"],
                            "home_team":target["home_team"],"away_team":target["away_team"],
                            "field":field,"existing_value":target[field],
                            "conflicting_value":value,"existing_sources":list(lineage[field]),
                            "incoming_source":source,
                        }
                        if conflict_policy=="raise":
                            raise ValueError(
                                f"Conflicting labels for {key} field {field}: {target[field]} vs {value}"
                            )
                        conflicts.append(conflict)
                        target[field]=""
                        lineage[field]=[]
                        blocked.add(field)
                    else:
                        target[field]=value
                        if source not in lineage[field]: lineage[field].append(source)
    if conflict_report is not None:
        conflict_report.extend(conflicts)
    if provenance_report is not None:
        for key in sorted(matches):
            provenance_report.append({
                "match": {k:matches[key][k] for k in FIELDS[:4]},
                "labels": {
                    field: {"value":matches[key][field], "sources":list(provenance[key][field])}
                    for field in LABEL_FIELDS if matches[key][field] not in ("",None)
                },
            })
    return [matches[k] for k in sorted(matches)]


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",action="append",required=True)
    p.add_argument("--output",default="data/combined-event-history.csv")
    p.add_argument("--conflict-policy",choices=("raise","exclude"),default="raise")
    p.add_argument("--conflict-report")
    p.add_argument("--provenance-report",help="JSON sidecar retaining per-match, per-label source lineage")
    a=p.parse_args()
    conflicts=[]; provenance=[]
    rows=merge(a.input,conflict_policy=a.conflict_policy,
               conflict_report=conflicts,provenance_report=provenance)
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
    with out.open("w",newline="",encoding="utf-8") as stream:
        w=csv.DictWriter(stream,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    if a.conflict_report:
        report=Path(a.conflict_report); report.parent.mkdir(parents=True,exist_ok=True)
        report.write_text(json.dumps({
            "policy":a.conflict_policy,"conflict_count":len(conflicts),
            "conflicting_fields_by_name":{field:sum(x["field"]==field for x in conflicts) for field in LABEL_FIELDS},
            "conflicts":conflicts,
        },indent=2),encoding="utf-8")
    if a.provenance_report:
        report=Path(a.provenance_report); report.parent.mkdir(parents=True,exist_ok=True)
        report.write_text(json.dumps({
            "version":1,"match_count":len(rows),"labelled_match_count":sum(bool(x["labels"]) for x in provenance),
            "source_files":[Path(x).name for x in a.input],"matches":provenance,
        },indent=2),encoding="utf-8")
    print({"matches":len(rows),"competitions":len({r["competition"] for r in rows}),
           "first5_labels":sum(r["first5_goal"]!="" for r in rows),
           "corner_labels":sum(r["home_corners"]!="" and r["away_corners"]!="" for r in rows),
           "card_labels":sum(r["home_cards"]!="" and r["away_cards"]!="" for r in rows),
           "half_time_labels":sum(r["half_time_home_goals"]!="" and r["half_time_away_goals"]!="" for r in rows),
           "excluded_conflicting_fields":len(conflicts),"conflict_policy":a.conflict_policy,
           "provenance_records":len(provenance) if a.provenance_report else None})
if __name__=="__main__": main()
