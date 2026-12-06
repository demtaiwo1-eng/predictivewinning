"""Fail-closed licence manifest checks for training and deployment artifacts."""
from __future__ import annotations
import json
from pathlib import Path

REQUIRED_TRUE = ("commercial_use", "machine_learning_training", "derived_model_deployment")

def validate_license_manifest(path: str | Path) -> dict:
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    required = ("source_name", "source_url", "license", "license_evidence_url",
                "permission_verified_by", "accessed_on", "attribution_text")
    missing = [key for key in required if not str(manifest.get(key, "")).strip()]
    if missing:
        raise ValueError("Licence manifest missing: " + ", ".join(missing))
    denied = [key for key in REQUIRED_TRUE if manifest.get(key) is not True]
    if denied:
        raise ValueError("Training blocked: manifest must explicitly confirm " + ", ".join(denied))
    return manifest
