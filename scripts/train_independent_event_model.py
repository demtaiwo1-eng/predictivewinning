"""Train and evaluate independent corners/cards/first-half models."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from predictivewinning.independent_event_model import load_event_matches, train_event_model

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--input",required=True)
    p.add_argument("--report",default="data/independent-event-report.json")
    p.add_argument("--model",default="data/independent-event-model.json")
    a=p.parse_args()
    rows=load_event_matches(a.input)
    result=train_event_model(rows)
    model=result.pop("model")
    result["data_policy"]="Train only from a source whose licence explicitly permits intended model training and deployment. Record source, licence, attribution and extraction date in the input manifest."
    result["feature_coverage"]={k:sum(1 for r in rows if r.get(v[0]) is not None and r.get(v[1]) is not None) for k,v in __import__("predictivewinning.independent_event_model",fromlist=["FEATURES"]).FEATURES.items()}
    Path(a.model).parent.mkdir(parents=True,exist_ok=True)
    Path(a.model).write_text(json.dumps(model.to_dict(),indent=2),encoding="utf-8")
    Path(a.report).parent.mkdir(parents=True,exist_ok=True)
    Path(a.report).write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
if __name__=="__main__": main()
