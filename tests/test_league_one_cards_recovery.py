from scripts.league_one_cards_recovery import build_plan, permitted_sources

def audit():
    return {"model_validation":{"near_pass_markets":[{"competition":"ENG_3_league-one","market":"cards_over_4_5",
      "test_matches":40,"calibration_matches":37,"brier":0.2357,"baseline_brier":0.2397,
      "log_loss":0.6647,"baseline_log_loss":0.6738,"ece":0.0278,"data_age_days":5,
      "reasons":["fewer than 50 out-of-sample matches"]}]}}

def registry(allowed=False):
    return {"competition_id":"ENG_3_league-one","market":"cards","sources":[{"source_id":"provider_x",
      "machine_learning_training":allowed,"access_cost_usd":0,"subscription_required":False,
      "payment_card_required":False,"paid_upgrade_required_for_scope":False,"competition_coverage":["ENG_3_league-one"],"market_coverage":["cards"],
      "license":"Written licence","license_evidence_url":"https://provider.example/permission",
      "source_url":"https://provider.example/data","admission_record":{"permission_status":"verified","permission_basis":"written_permission","permission_evidence_url":"https://provider.example/permission.pdf","permission_scope":["ENG_3_league-one","cards","machine_learning_training","derived_model_deployment"],"upstream_provenance_verified":True,"upstream_providers":["provider_x"],"zero_cost_verified":True}}]}

def test_current_registry_blocks_even_when_metrics_near_pass():
    p=build_plan(audit(),registry(False))
    assert p["status"]=="blocked_waiting_for_verified_source_permission"
    assert p["target"]["test_sample_gap"]==10 and p["target"]["calibration_sample_gap"]==0
    assert p["target"]["baseline_comparisons_pass"] and p["target"]["calibration_error_pass"]
    assert not p["share_code_requested"] and not p["wager_placed"]

def test_permission_does_not_remove_holdout_gap():
    p=build_plan(audit(),registry(True))
    assert p["status"]=="licensed_data_acquisition_required"
    assert p["source_permissions"]["verified_eligible_source_ids"]==["provider_x"]
    assert p["target"]["test_sample_gap"]==10

def test_source_audit_zero_rows_is_reported():
    p=build_plan(audit(),registry(True),{"eligible_matches":0,"rejected_rows":{"unlicensed":203}})
    assert p["status"]=="source_permitted_but_no_eligible_rows"
    assert p["source_permissions"]["source_audit_rejections"]=={"unlicensed":203}

def test_wrong_market_scope_is_rejected():
    r=registry(True); r["sources"][0]["market_coverage"]=["results"]
    assert permitted_sources(r)==[]


def test_recovery_rejects_paid_or_unverified_sources():
    r=registry(True)
    r["sources"][0]["access_cost_usd"]=29.99
    assert permitted_sources(r)==[]
    r=registry(True)
    r["sources"][0]["access_cost_usd"]=False
    assert permitted_sources(r)==[]
    r=registry(True)
    r["sources"][0]["subscription_required"]=True
    assert permitted_sources(r)==[]
    r=registry(True)
    r["sources"][0]["payment_card_required"]=True
    assert permitted_sources(r)==[]
    r=registry(True)
    r["sources"][0]["paid_upgrade_required_for_scope"]=True
    assert permitted_sources(r)==[]
