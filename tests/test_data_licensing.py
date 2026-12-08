import json
import pytest
from predictivewinning.data_licensing import validate_license_manifest

def manifest():
    return {
        "source_name":"Test provider","source_url":"https://example.test/data",
        "license":"CC-BY-4.0","license_evidence_url":"https://example.test/license",
        "permission_verified_by":"Reviewer","accessed_on":"2026-12-06",
        "use_scope":"commercial_public","commercial_use":True,"noncommercial_use":True,
        "machine_learning_training":True,"derived_model_deployment":True,
        "attribution_text":"Credit provider"
    }

def test_accepts_explicitly_permitted_manifest(tmp_path):
    p=tmp_path/"license.json"; p.write_text(json.dumps(manifest()))
    assert validate_license_manifest(p)["license"]=="CC-BY-4.0"

def test_blocks_commercial_scope_without_commercial_rights(tmp_path):
    data=manifest(); data["commercial_use"]=False
    p=tmp_path/"license.json"; p.write_text(json.dumps(data))
    with pytest.raises(ValueError,match="commercial_use"):
        validate_license_manifest(p)

def test_requires_license_evidence(tmp_path):
    data=manifest(); data["license_evidence_url"]=""
    p=tmp_path/"license.json"; p.write_text(json.dumps(data))
    with pytest.raises(ValueError,match="license_evidence_url"):
        validate_license_manifest(p)


def test_allows_private_noncommercial_scope_when_explicitly_permitted(tmp_path):
    data=manifest(); data["use_scope"]="private_noncommercial"
    data["commercial_use"]=False; data["noncommercial_use"]=True
    p=tmp_path/"license.json"; p.write_text(json.dumps(data))
    assert validate_license_manifest(p)["use_scope"]=="private_noncommercial"
