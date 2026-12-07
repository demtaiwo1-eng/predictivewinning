"""Capture visible SportyBet team-information panels with ordinary headless Chrome.

This is a read-only public-page collector. It does not sign in, select odds, use
proxies, evade access controls, or submit bets. Captured form cards lack dates
and stable match IDs, so the output is context-only and never feeds probabilities.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.sportybet_team_info import build_team_info_record, normalize_name, parse_form_card

LIST_URL = "https://www.sportybet.com/ng/sport/football"


def _form_cards(driver, selector: str) -> list[dict]:
    from selenium.webdriver.common.by import By

    cards = driver.find_elements(By.CSS_SELECTOR, selector)
    parsed = []
    for index, element in enumerate(cards):
        item = parse_form_card(element.text, order=index)
        if item:
            parsed.append(item)
    return parsed


def _matching_event_cards(driver, fixture: dict):
    from selenium.webdriver.common.by import By

    home = normalize_name(fixture.get("home"))
    away = normalize_name(fixture.get("away"))
    league = normalize_name(fixture.get("league"))
    matches = []
    for card in driver.find_elements(By.CSS_SELECTOR, ".m-table-cell.m-main-mid"):
        text = normalize_name(card.text)
        if home and away and home in text and away in text:
            matches.append(card)
    if len(matches) > 1 and league:
        narrowed = [card for card in matches if league in normalize_name(card.text)]
        if narrowed:
            matches = narrowed
    return matches


def _wait_for_list(driver, timeout: int = 15) -> None:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    WebDriverWait(driver, timeout).until(
        lambda current: len(current.find_elements(By.CSS_SELECTOR, ".m-table-cell.m-main-mid")) > 0
    )


def _capture_fixture(driver, fixture: dict, timeout: int = 8) -> dict:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    matches = _matching_event_cards(driver, fixture)
    if len(matches) != 1:
        raise ValueError(f"Expected one visible event card; found {len(matches)}")

    before_url = driver.current_url
    matches[0].click()
    WebDriverWait(driver, timeout).until(
        lambda current: (
            "sr:match:" in current.current_url
            and current.find_elements(By.CSS_SELECTOR, ".sr-lmt-plus__wrapper")
        )
    )
    detail_nodes = driver.find_elements(By.CSS_SELECTOR, ".m-eventDetail")
    panel_nodes = driver.find_elements(By.CSS_SELECTOR, ".sr-lmt-plus__wrapper")
    if not detail_nodes or not panel_nodes:
        raise ValueError("The public match-information panel did not load")

    page_header = detail_nodes[0].text
    panel_text = " ".join(node.text for node in panel_nodes if node.text)
    home_form = _form_cards(driver, ".sr-last-matches--left .sr-last-matches__match")
    away_form = _form_cards(driver, ".sr-last-matches--right .sr-last-matches__match")

    record = build_team_info_record(
        fixture=fixture,
        source_url=driver.current_url,
        page_header=page_header,
        panel_text=panel_text,
        home_form=home_form,
        away_form=away_form,
        captured_at=datetime.now(timezone.utc).isoformat(),
    )
    record["page_header"] = " ".join(page_header.split())
    record["panel_available"] = True
    record["form_card_count"] = {"home": len(home_form), "away": len(away_form)}
    if driver.current_url == before_url:
        raise ValueError("Match card did not open a distinct match-detail URL")
    return record


def _fixture_priority(fixture: dict) -> tuple:
    """Prioritize fixtures with the most active prices in the configured research band."""
    eligible = 0
    for market in fixture.get("markets", []):
        for outcome in market.get("outcomes", []):
            try:
                odds = float(outcome.get("odds"))
            except (TypeError, ValueError):
                continue
            if outcome.get("active") and 2.80 <= odds <= 3.60:
                eligible += 1
    return (-eligible, str(fixture.get("kickoff") or ""), str(fixture.get("event_id") or ""))


def collect(snapshot: dict, max_fixtures: int = 12, pause_seconds: float = 0.5) -> dict:
    fixtures = (snapshot or {}).get("fixtures") or []
    prioritized_fixtures = sorted(fixtures, key=_fixture_priority)
    selected_fixtures = prioritized_fixtures[:max(0, int(max_fixtures))]
    report = {
        "status": "not_started",
        "source_url": LIST_URL,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "source_snapshot_captured_at": (snapshot or {}).get("captured_at"),
        "fixture_count_requested": len(selected_fixtures),
        "priority_rule": "highest count of active outcomes priced 2.80–3.60, then kickoff and event ID",
        "prioritized_event_ids": [str(item.get("event_id") or "") for item in selected_fixtures],
        "captured_count": 0,
        "records": [],
        "errors": [],
        "usage_policy": "context_only; recent-form cards have no visible dates or stable match IDs and are not model inputs or training labels",
        "wager_placed": False,
        "share_code_requested": False,
    }
    if not fixtures or max_fixtures <= 0:
        report["status"] = "no_fixtures"
        return report

    driver = None
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options

        options = Options()
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--window-size=1280,900")
        options.page_load_strategy = "eager"
        driver = webdriver.Chrome(options=options)
        driver.set_page_load_timeout(20)
        driver.get(LIST_URL)
        _wait_for_list(driver)

        for fixture in selected_fixtures:
            event_id = str(fixture.get("event_id") or "")
            try:
                if "sr:match:" not in driver.current_url:
                    pass
                else:
                    driver.get(LIST_URL)
                    _wait_for_list(driver)
                record = _capture_fixture(driver, fixture)
                report["records"].append(record)
            except Exception as exc:
                report["errors"].append({
                    "event_id": event_id,
                    "event": f'{fixture.get("home", "")} vs {fixture.get("away", "")}',
                    "error": str(exc)[:300],
                })
            finally:
                if "sr:match:" in driver.current_url:
                    try:
                        driver.back()
                        _wait_for_list(driver, timeout=10)
                    except Exception:
                        driver.get(LIST_URL)
                        _wait_for_list(driver, timeout=15)
                if pause_seconds:
                    time.sleep(max(0.0, float(pause_seconds)))

        report["captured_count"] = len(report["records"])
        report["status"] = (
            "captured" if report["captured_count"] == report["fixture_count_requested"]
            else "partial" if report["captured_count"]
            else "unavailable"
        )
    except Exception as exc:
        report["status"] = "browser_unavailable_or_page_blocked"
        report["errors"].append({"error": str(exc)[:500]})
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", default="data/sportybet-live-snapshot.json")
    parser.add_argument("--output", default="data/sportybet-team-info.json")
    parser.add_argument("--max-fixtures", type=int, default=12)
    parser.add_argument("--pause", type=float, default=0.5)
    args = parser.parse_args()

    snapshot_path = Path(args.snapshot)
    if not snapshot_path.is_file():
        report = {"status": "snapshot_missing", "records": [], "errors": [{"error": str(snapshot_path)}]}
    else:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        report = collect(snapshot, args.max_fixtures, args.pause)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report.get("status"),
        "fixture_count_requested": report.get("fixture_count_requested", 0),
        "captured_count": report.get("captured_count", 0),
        "error_count": len(report.get("errors", [])),
        "output": str(output),
        "model_inputs_added": False,
        "wager_placed": False,
    }, indent=2))


if __name__ == "__main__":
    main()
