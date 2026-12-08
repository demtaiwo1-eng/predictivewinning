"""Train, calibrate and persist the historical team model."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from predictivewinning.historical_model import load_matches, train_evaluate, predict_upcoming
from predictivewinning.data_licensing import validate_license_manifest

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",required=True,help="CSV with date,home_team,away_team,home_goals,away_goals")
    parser.add_argument("--license-manifest",required=True,help="Manifest confirming rights for training and deployment")
    parser.add_argument("--output",default="data/historical-model-report.json")
    parser.add_argument("--model-output",default="data/historical-team-model.json")
    parser.add_argument("--home",help="Optional home team for a current model estimate")
    parser.add_argument("--away",help="Optional away team for a current model estimate")
    args=parser.parse_args()
    licence=validate_license_manifest(args.license_manifest)
    rows=load_matches(args.input)
    result=train_evaluate(rows)
    model=result.pop("model")
    result["source"]={"file":Path(args.input).name,
        "data_policy":"Licence manifest checked for explicit commercial use, ML training and derived-model deployment.",
        "licence_manifest":licence,
        "features":"Historical scores, home/away splits, opponent-adjusted Elo and exponentially weighted team scoring/conceding rates.",
        "excluded":"Bookmaker odds, future results, post-match statistics, and unavailable xG/corners/cards."}
    if bool(args.home) != bool(args.away): raise SystemExit("Supply both --home and --away, or neither.")
    if args.home: result["upcoming_estimate"]=predict_upcoming(model,args.home,args.away)
    model_path=Path(args.model_output); model_path.parent.mkdir(parents=True,exist_ok=True)
    model_path.write_text(json.dumps(model.to_dict(),indent=2),encoding="utf-8")
    result["model_artifact"]=str(model_path)
    target=Path(args.output); target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps(result,indent=2,ensure_ascii=False))

if __name__=="__main__": main()
