"""Read-only smoke test for the deployed PredictiveWinning service."""
from __future__ import annotations
import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def get_json(url, timeout):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "PredictiveWinning-Diagnostics/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read().decode("utf-8")
    except HTTPError as exc:
        return exc.code, {"error": "HTTP error", "status": exc.code}
    except (URLError, TimeoutError, OSError) as exc:
        return 0, {"error": type(exc).__name__}
    try:
        return status, json.loads(body)
    except json.JSONDecodeError:
        return status, {"error": "Non-JSON response"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="https://predictivewinning.onrender.com")
    parser.add_argument("--timeout", type=float, default=12)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    results = {}
    for name, path in (("health", "/health"), ("status", "/api/status"), ("history", "/api/history")):
        code, payload = get_json(base + path, args.timeout)
        results[name] = {"http_status": code, "response": payload}
    status = results["status"]["response"]
    history_code = results["history"]["http_status"]
    recommendations = []
    if results["health"]["http_status"] != 200:
        recommendations.append("Render service health check failed; inspect deployment and application logs.")
    if status.get("audit_storage") != "supabase":
        recommendations.append("Durable Supabase audit storage is not configured on the deployed service.")
    if history_code != 200:
        recommendations.append("History API failed. Inspect Render logs for the sanitized Supabase HTTP status; verify the server-side key belongs to this exact project and has service-role privileges.")
    if not status.get("historical_model_available"):
        recommendations.append("Train and deploy the historical goals model before enabling goal-market candidates.")
    if not status.get("independent_event_model_available"):
        recommendations.append("Train and deploy the independent event model before scanning corners, cards or first-half markets.")
    if not status.get("first5_live_market_enabled"):
        recommendations.append("First-five-minute market remains disabled until its competition-specific validation gate passes.")
    results["recommendations"] = recommendations
    results["share_code_created"] = False
    results["wager_placed"] = False
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
