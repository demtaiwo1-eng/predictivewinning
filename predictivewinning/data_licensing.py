"""Fail-closed licence manifest checks for training and model deployment."""
from __future__ import annotations
import json
from pathlib import Path

def validate_license_manifest(path: str | Path) -> dict:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    required = ("source_name", "source_url", "license", "license_evidence_url",
                "permission_verified_by", "accessed_on", "attribution_text",
                "use_scope")
    missing = [key for key in required if not str(manifest.get(key, "")).strip()]
    if missing:
        raise ValueError("Licence manifest missing: " + ", ".join(missing))
    if manifest.get("use_scope") not in {"private_noncommercial", "commercial_public"}:
        raise ValueError("use_scope must be private_noncommercial or commercial_public")
    for key in ("machine_learning_training", "derived_model_deployment"):
        if manifest.get(key) is not True:
            raise ValueError("Training blocked: manifest must explicitly confirm " + key)
    if manifest["use_scope"] == "commercial_public" and manifest.get("commercial_use") is not True:
        raise ValueError("Training blocked: commercial_public scope requires commercial_use permission")
    if manifest["use_scope"] == "private_noncommercial" and manifest.get("noncommercial_use") is not True:
        raise ValueError("Training blocked: private_noncommercial scope requires noncommercial_use permission")
    return manifest
