"""Discover SportyBet's live sport catalogue without guessing provider IDs.

The public web endpoints are undocumented and unsupported. Catalogue discovery
is research-only: it does not imply that a sport's markets, historical labels,
or independent model gates are ready for selection.
"""
from __future__ import annotations

from typing import Any


def _records(value: Any):
    """Yield dictionary records from common provider envelope/list shapes."""
    if isinstance(value, dict):
        yield value
        for key in ("sports", "sportList", "items", "list", "data", "result"):
            child = value.get(key)
            if isinstance(child, (dict, list)):
                yield from _records(child)
    elif isinstance(value, list):
        for child in value:
            yield from _records(child)


def normalize_sport_catalog(payload: Any, source_endpoint: str) -> list[dict]:
    """Normalize only explicit provider IDs/names; never synthesize sport IDs."""
    if not isinstance(payload, dict):
        raise ValueError("Sport catalogue response must be a JSON object.")
    if payload.get("bizCode") not in (None, 10000, "10000"):
        raise ValueError(f"Sport catalogue rejected by provider: bizCode={payload.get('bizCode')}")
    found: dict[str, dict] = {}
    for row in _records(payload):
        sport_id = row.get("sportId", row.get("id"))
        name = row.get("sportName", row.get("name", row.get("desc")))
        if sport_id is None or not isinstance(name, str) or not name.strip():
            continue
        sid = str(sport_id).strip()
        label = name.strip()
        if not sid or not label:
            continue
        found.setdefault(sid, {
            "sport_id": sid,
            "name": label,
            "code": str(row.get("sportCode") or row.get("code") or "").strip() or None,
            "source_endpoint": source_endpoint,
            "selection_ready": False,
            "selection_block_reason": (
                "Sport-specific historical labels, market taxonomy, and independent "
                "out-of-sample validation have not been established."
            ),
        })
    return sorted(found.values(), key=lambda item: (item["name"].casefold(), item["sport_id"]))


def discover_sports(client) -> dict:
    """Read SportyBet's public sport catalogue endpoints, preferring ordered list."""
    errors = []
    for endpoint in ("/factsCenter/orderedSportList", "/factsCenter/sportList"):
        try:
            payload = client._request(endpoint)
            sports = normalize_sport_catalog(payload, endpoint)
            if sports:
                return {
                    "source": "SportyBet public web catalogue (undocumented; unsupported)",
                    "official_developer_api": False,
                    "catalogue_endpoint": endpoint,
                    "sports": sports,
                    "sport_count": len(sports),
                    "selection_ready_count": 0,
                    "wager_placed": False,
                }
            errors.append(f"{endpoint}: no explicit sport IDs/names in response")
        except Exception as exc:
            errors.append(f"{endpoint}: {type(exc).__name__}: {str(exc)[:200]}")
    return {
        "source": "SportyBet public web catalogue (undocumented; unsupported)",
        "official_developer_api": False,
        "catalogue_endpoint": None,
        "sports": [],
        "sport_count": 0,
        "selection_ready_count": 0,
        "errors": errors,
        "wager_placed": False,
    }
