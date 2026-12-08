#!/usr/bin/env python3
"""Fail-closed eligibility report for historical goal-market model validation."""
import argparse,json
from pathlib import Path

def evaluate(report,metadata):
    sample=report["sample"]; age=int(metadata["age_days"])
    common={"test_matches":int(sample["test"]),"calibration_matches":int(sample["calibration"]),
            "data_age_days":age}
    markets={}
    for name,m in report["metrics"].items():
        cal=m["calibrated"]; base=m["training_rate_baseline"]
        checks={
          "test_sample_at_least_50":common["test_matches"]>=50,
          "calibration_sample_at_least_30":common["calibration_matches"]>=30,
          "data_no_older_than_365_days":0<=age<=365,
          "brier_better_than_baseline":cal["brier_score"]<base["brier_score"],
          "log_loss_better_than_baseline":cal["log_loss"]<base["log_loss"],
          "ece_at_most_0_05":cal["ece_10_bins"]<=0.05
        }
        markets[name]={"checks":checks,"approved":all(checks.values()),
          "calibrated":cal,"training_rate_baseline":base}
    return {"status":"approved" if any(x["approved"] for x in markets.values()) else "blocked",
      "approved_markets":[k for k,v in markets.items() if v["approved"]],
      "common_sample":common,"markets":markets,
      "policy":"All gates are conjunctive; no thresholds are relaxed. This validates historical goal probabilities only, not live prices or a SportyBet booking code."}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--report",required=True);p.add_argument("--metadata",required=True);p.add_argument("--output",required=True)
    a=p.parse_args()
    result=evaluate(json.loads(Path(a.report).read_text()),json.loads(Path(a.metadata).read_text()))
    Path(a.output).write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
