"""Train and evaluate independent corners/cards/first-half models."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from predictivewinning.independent_event_model import load_event_matches, train_event_model
from predictivewinning.data_licensing import validate_license_manifest
from scripts.audit_league_one_cards_sources import load_registry, source_is_eligible, parse_date, valid_count
import csv


def validate_league_one_cards_training_rows(input_path, registry_path="docs/league-one-cards-source-registry.json"):
    """Reject any League One card labels not admitted by the exact-scope source registry."""
    registry = load_registry(Path(registry_path))
    seen = set()
    admitted = 0
    with open(input_path, newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        for number, row in enumerate(reader, 2):
            competition = (row.get("competition") or "").strip()
            if competition not in {"ENG_3_league-one", "League One", "EFL League One"}:
                continue
            home_cards, away_cards = row.get("home_cards"), row.get("away_cards")
            if not str(home_cards or "").strip() and not str(away_cards or "").strip():
                continue
            if not valid_count(home_cards) or not valid_count(away_cards):
                raise ValueError(f"League One cards training blocked at CSV row {number}: incomplete card labels")
            if not parse_date(row.get("date", "")):
                raise ValueError(f"League One cards training blocked at CSV row {number}: invalid match date")
            permitted, reason = source_is_eligible(str(row.get("cards_source_id") or "").strip(), row, registry)
            if not permitted:
                raise ValueError(f"League One cards training blocked at CSV row {number}: {reason}")
            identity = (str(row.get("date")).strip(), str(row.get("home_team")).strip().casefold(),
                        str(row.get("away_team")).strip().casefold())
            if identity in seen:
                raise ValueError(f"League One cards training blocked at CSV row {number}: duplicate match identity")
            seen.add(identity)
            admitted += 1
    return {"admitted_league_one_card_matches": admitted, "source_registry": str(registry_path)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True)
    p.add_argument("--license-manifest",required=True)
    p.add_argument("--report",default="data/independent-event-report.json")
    p.add_argument("--model",default="data/independent-event-model.json")
    p.add_argument("--cards-source-registry",default="docs/league-one-cards-source-registry.json")
    p.add_argument("--future-quarantine-report",default="data/future-dated-training-rows-quarantine.json")
    a=p.parse_args()
    licence=validate_license_manifest(a.license_manifest)
    league_one_cards_admission=validate_league_one_cards_training_rows(a.input,a.cards_source_registry)
    rows=load_event_matches(a.input, quarantine_path=a.future_quarantine_report)
    quarantine=json.loads(Path(a.future_quarantine_report).read_text(encoding="utf-8"))
    result=train_event_model(rows)
    model=result.pop("model")
    result["data_policy"]="Licence manifest checked for the declared private-noncommercial or commercial-public scope, ML training and derived-model deployment."
    result["licence_manifest"]=licence
    result["league_one_cards_admission"]=league_one_cards_admission
    result["future_date_quarantine"]={
        "report_path":a.future_quarantine_report,
        "quarantined_row_count":quarantine["quarantined_row_count"],
        "training_rows_after_quarantine":len(rows),
    }
    result["feature_coverage"]={k:sum(1 for r in rows if r.get(v[0]) is not None and r.get(v[1]) is not None) for k,v in __import__("predictivewinning.independent_event_model",fromlist=["FEATURES"]).FEATURES.items()}
    result["feature_coverage"]["first5_goal_labelled"]=sum(1 for r in rows if r.get("first5_goal") is not None)
    Path(a.model).parent.mkdir(parents=True,exist_ok=True)
    Path(a.model).write_text(json.dumps(model.to_dict(),indent=2),encoding="utf-8")
    Path(a.report).parent.mkdir(parents=True,exist_ok=True)
    Path(a.report).write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
if __name__=="__main__": main()
