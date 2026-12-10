#!/usr/bin/env python3
"""Fail-closed diagnosis and recovery plan for EFL League One cards."""
from __future__ import annotations
import argparse, json
from datetime import datetime, timezone
from pathlib import Path

COMP="ENG_3_league-one"; MARKET="cards_over_4_5"
MIN_TEST=50; MIN_CAL=30; MAX_AGE=365; MAX_ECE=0.05

def read_json(path):
    if not path.is_file(): raise FileNotFoundError(f"Required report not found: {path}")
    value=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value,dict): raise ValueError(f"Expected JSON object: {path}")
    return value

def permitted_sources(registry):
    if registry.get("competition_id")!=COMP or registry.get("market")!="cards":
        raise ValueError("Registry must be scoped to ENG_3_league-one aggregate cards.")
    return sorted({str(s["source_id"]) for s in registry.get("sources",[]) if
        isinstance(s.get("access_cost_usd"), (int, float)) and
        not isinstance(s.get("access_cost_usd"), bool) and s.get("access_cost_usd") == 0 and
        s.get("subscription_required") is False and
        s.get("payment_card_required") is False and
        s.get("paid_upgrade_required_for_scope") is False and
        s.get("machine_learning_training") is True and
        COMP in s.get("competition_coverage",[]) and "cards" in s.get("market_coverage",[]) and
        str(s.get("license","")).strip() and str(s.get("license_evidence_url","")).strip() and
        str(s.get("source_url","")).strip() and str(s.get("source_id","")).strip() and
        isinstance(s.get("admission_record"),dict) and
        s["admission_record"].get("permission_status")=="verified" and
        s["admission_record"].get("permission_basis") in {"written_permission","explicit_compatible_license"} and
        str(s["admission_record"].get("permission_evidence_url") or "").strip() and
        {"ENG_3_league-one","cards","machine_learning_training","derived_model_deployment"}.issubset(set(s["admission_record"].get("permission_scope",[]))) and
        s["admission_record"].get("upstream_provenance_verified") is True and
        bool(s["admission_record"].get("upstream_providers")) and
        s["admission_record"].get("zero_cost_verified") is True})

def build_plan(readiness, registry, source_audit=None, generated_at=None):
    validation=readiness.get("model_validation",{})
    target=next((x for x in validation.get("near_pass_markets",[]) if
        x.get("competition")==COMP and x.get("market")==MARKET),None)
    target=target or validation.get("markets",{}).get(f"{COMP}:{MARKET}")
    sources=permitted_sources(registry)
    t=target or {}
    tests=int(t.get("test_matches") or 0); calibration=int(t.get("calibration_matches") or 0)
    age=t.get("data_age_days"); ece=t.get("ece")
    brier=t.get("brier"); base_brier=t.get("baseline_brier")
    loss=t.get("log_loss"); base_loss=t.get("baseline_log_loss")
    baseline_ok=(brier is not None and base_brier is not None and brier<base_brier and
                 loss is not None and base_loss is not None and loss<base_loss)
    calibration_ok=ece is not None and float(ece)<=MAX_ECE
    fresh_ok=age is not None and 0<=int(age)<=MAX_AGE
    eligible_rows=int((source_audit or {}).get("eligible_matches") or 0)
    if not target: status="target_market_missing_from_audit"
    elif not sources: status="blocked_waiting_for_verified_source_permission"
    elif source_audit is not None and eligible_rows==0: status="source_permitted_but_no_eligible_rows"
    elif tests<MIN_TEST or calibration<MIN_CAL or not fresh_ok: status="licensed_data_acquisition_required"
    elif not baseline_ok or not calibration_ok: status="retrain_and_revalidate_required"
    else: status="fresh_retraining_and_full_gate_confirmation_required"
    actions=[]
    if not sources: actions.append({"priority":"critical","action":"Find a genuinely zero-cost source with verified ML-training permission for EFL League One aggregate cards before ingesting candidate rows.","detail":"Public availability is not permission. The source must also require no subscription, payment card, or paid upgrade for the required scope."})
    if tests<MIN_TEST: actions.append({"priority":"high","action":f"Raise the untouched chronological test set from {tests} to at least {MIN_TEST} using licensed, independently labelled matches.","detail":f"Current holdout gap: {MIN_TEST-tests}. Raw-row requirement may be larger due to chronological splits."})
    if calibration<MIN_CAL: actions.append({"priority":"high","action":f"Raise calibration matches from {calibration} to at least {MIN_CAL}.","detail":f"Current calibration gap: {MIN_CAL-calibration}."})
    if not baseline_ok: actions.append({"priority":"high","action":"Improve or reject the model unless both Brier and log loss beat the training-rate baseline on the untouched test set.","detail":"Never tune against the final test partition."})
    if not calibration_ok: actions.append({"priority":"high","action":"Recalibrate on the calibration partition and recheck ECE on the untouched test set.","detail":f"ECE must be <= {MAX_ECE}."})
    if not fresh_ok: actions.append({"priority":"high","action":"Acquire recent eligible labels; newest label must be no older than 365 days.","detail":f"Reported data age: {age!r}."})
    actions += [
      {"priority":"required","action":"Run source audit, independent event-model trainer, readiness audit and live price validator in that order.","detail":"Freeze model configuration before evaluating the untouched final test."},
      {"priority":"required","action":"Request a single non-staking SportyBet share code only after at least one selection passes every unchanged gate and exact live-market revalidation.","detail":"This diagnostic never requests a code or places a wager."}]
    return {"report_version":1,"generated_at_utc":generated_at or datetime.now(timezone.utc).isoformat(),
      "purpose":"Evidence-based recovery plan for ENG_3_league-one/cards_over_4_5.","status":status,
      "target":{"competition":COMP,"market":MARKET,"test_matches":tests,"minimum_test_matches":MIN_TEST,
        "test_sample_gap":max(0,MIN_TEST-tests),"calibration_matches":calibration,
        "minimum_calibration_matches":MIN_CAL,"calibration_sample_gap":max(0,MIN_CAL-calibration),
        "brier":brier,"baseline_brier":base_brier,"log_loss":loss,"baseline_log_loss":base_loss,
        "ece":ece,"maximum_ece":MAX_ECE,"data_age_days":age,"maximum_data_age_days":MAX_AGE,
        "existing_reasons":t.get("reasons",[]),"baseline_comparisons_pass":baseline_ok,
        "calibration_error_pass":calibration_ok,"freshness_pass":fresh_ok},
      "source_permissions":{"verified_eligible_source_ids":sources,"eligible_source_count":len(sources),
        "eligible_rows_in_source_audit":eligible_rows if source_audit is not None else None,
        "source_audit_rejections":(source_audit or {}).get("rejected_rows",{}),
        "permission_required_before_ingestion":not bool(sources)},
      "actions":actions,"guardrails":["No synthetic, inferred, duplicated or odds-derived labels.",
        "Every row must retain its actual source ID, URL, date and exact card definition.",
        "Each candidate must have verified permission evidence, complete upstream provenance and independent zero-cost verification before ingestion.",
        "Written permission must cover this competition, market, ML training and intended derived-model use.",
        "No source may require payment, a subscription, a payment card, or a paid upgrade for the required scope.",
        "Do not change the 50-test, 30-calibration, Brier, log-loss, ECE or 365-day gates.",
        "Do not tune against the final holdout.","No automatic deployment, share-code request, stake or wager placement."],
      "approval_thresholds_changed":False,"share_code_requested":False,"wager_placed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--readiness",type=Path,default=Path("data/selection-readiness-audit.json"))
    p.add_argument("--registry",type=Path,default=Path("docs/league-one-cards-source-registry.json"))
    p.add_argument("--source-audit",type=Path)
    p.add_argument("--output",type=Path,default=Path("data/league-one-cards-recovery-plan.json"))
    a=p.parse_args()
    plan=build_plan(read_json(a.readiness),read_json(a.registry),read_json(a.source_audit) if a.source_audit else None)
    a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(plan,indent=2),encoding="utf-8")
    print(json.dumps({"output":str(a.output),"status":plan["status"],"test_matches":plan["target"]["test_matches"],
      "test_sample_gap":plan["target"]["test_sample_gap"],"eligible_source_count":plan["source_permissions"]["eligible_source_count"],
      "share_code_requested":False,"wager_placed":False},indent=2))
    return 0
if __name__=="__main__": raise SystemExit(main())
