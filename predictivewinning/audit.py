"""Append-only audit storage with Supabase REST and a local development fallback."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

DEFAULT_PATH = Path("data/predictions.jsonl")
TABLE = "pw_prediction_audit"


class AuditStoreError(RuntimeError):
    """Raised when configured durable audit storage cannot be reached."""


def _supabase_config():
    base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if base_url:
        parsed = urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
            raise AuditStoreError("SUPABASE_URL must be the HTTPS project URL, e.g. https://your-project.supabase.co.")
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
    try:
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
        with urlopen(request, timeout=8) as response:
            raw = response.read()
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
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
            "status": "eq.PENDING",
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



def record_odds_snapshot(snapshot: dict) -> dict:
    """Append a complete, timestamped SportyBet board to the private Supabase audit table.

    The entire source snapshot is retained (including prices outside the candidate
    band) so later settlement can be joined by exact provider identifiers.
    This function deliberately has no ephemeral-file success fallback.
    """
    import hashlib

    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("fixtures"), list):
        raise AuditStoreError("Odds snapshot is malformed; refusing to archive it.")
    config = _supabase_config()
    if not config:
        raise AuditStoreError("Durable odds history requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    snapshot_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    fixtures = snapshot.get("fixtures", [])
    markets = [market for fixture in fixtures for market in (fixture.get("markets") or [])]
    outcomes = [outcome for market in markets for outcome in (market.get("outcomes") or [])]
    active = [outcome for outcome in outcomes if outcome.get("active") is True]
    priced = []
    for outcome in active:
        try:
            price = float(outcome.get("odds"))
        except (TypeError, ValueError):
            continue
        if price > 1:
            priced.append(outcome)
    recorded_at = datetime.now(timezone.utc).isoformat()
    payload = {
        "record_type": "sportybet_odds_snapshot",
        "schema_version": 1,
        "recorded_at": recorded_at,
        "captured_at": snapshot.get("captured_at"),
        "snapshot_sha256": snapshot_hash,
        "fixture_count": len(fixtures),
        "market_count": len(markets),
        "active_outcome_count": len(active),
        "priced_active_outcome_count": len(priced),
        "source": snapshot.get("source"),
        "source_url": snapshot.get("source_url"),
        "snapshot": snapshot,
        "settlement_status": "unsettled",
        "training_eligible": False,
    }
    _request("POST", "", {
        "recorded_at": recorded_at,
        "status": "ODDS_SNAPSHOT",
        "payload": payload,
    })
    return {
        "status": "persisted",
        "recorded_at": recorded_at,
        "captured_at": payload["captured_at"],
        "snapshot_sha256": snapshot_hash,
        "fixture_count": len(fixtures),
        "market_count": len(markets),
        "active_outcome_count": len(active),
        "priced_active_outcome_count": len(priced),
    }


def read_odds_snapshots(limit: int = 100) -> list[dict]:
    """Read archived odds snapshots; never returns prediction rows as odds history."""
    if not _supabase_config():
        raise AuditStoreError("Durable odds history is not configured.")
    safe_limit = max(1, min(int(limit), 500))
    query = "?" + urlencode({
        "select": "payload",
        "status": "eq.ODDS_SNAPSHOT",
        "order": "recorded_at.desc",
        "limit": str(safe_limit),
    })
    rows = _request("GET", query)
    if not isinstance(rows, list):
        raise AuditStoreError("Supabase odds history returned an unexpected result.")
    return [
        row["payload"] for row in rows
        if isinstance(row, dict) and isinstance(row.get("payload"), dict)
        and row["payload"].get("record_type") == "sportybet_odds_snapshot"
    ]
