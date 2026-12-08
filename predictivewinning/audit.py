"""Append-only audit storage with Supabase REST and a local development fallback."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DEFAULT_PATH = Path("data/predictions.jsonl")
TABLE = "pw_prediction_audit"


class AuditStoreError(RuntimeError):
    """Raised when configured durable audit storage cannot be reached."""


def _supabase_config():
    base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if bool(base_url) != bool(service_key):
        raise AuditStoreError(
            "Configure both SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY for durable audit storage."
        )
    return (base_url, service_key) if base_url and service_key else None


def audit_storage_mode() -> str:
    return "supabase" if _supabase_config() else "local_file"


def _request(method: str, path: str, body: dict | None = None):
    config = _supabase_config()
    if not config:
        raise AuditStoreError("Supabase audit storage is not configured.")
    base_url, service_key = config
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{base_url}/rest/v1/{TABLE}{path}",
        data=data,
        method=method,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Prefer": "return=minimal" if method == "POST" else "return=representation",
        },
    )
    try:
        with urlopen(request, timeout=8) as response:
            raw = response.read()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        status = getattr(exc, "code", None)
        raise AuditStoreError(
            f"Supabase audit storage request failed{f' (HTTP {status})' if status else ''}."
        ) from exc
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuditStoreError("Supabase audit storage returned an invalid response.") from exc


def record_prediction(payload: dict, path: Path = DEFAULT_PATH) -> dict:
    record = {
        **payload,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "status": "PENDING",
    }
    config = _supabase_config()
    if config:
        _request("POST", "", {
            "recorded_at": record["recorded_at"],
            "status": record["status"],
            "payload": record,
        })
        return record

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_predictions(path: Path = DEFAULT_PATH) -> list[dict]:
    if _supabase_config():
        query = "?" + urlencode({
            "select": "payload",
            "order": "recorded_at.desc",
            "limit": "500",
        })
        rows = _request("GET", query)
        if not isinstance(rows, list):
            raise AuditStoreError("Supabase audit storage returned an unexpected result.")
        return [row["payload"] for row in rows if isinstance(row, dict) and isinstance(row.get("payload"), dict)]

    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows
