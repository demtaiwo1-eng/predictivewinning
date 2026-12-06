"""Append-only JSONL audit log for forecasts and settlement outcomes."""
import json
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PATH = Path("data/predictions.jsonl")


def record_prediction(payload: dict, path: Path = DEFAULT_PATH) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        **payload,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "status": "PENDING",
    }
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_predictions(path: Path = DEFAULT_PATH) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows
