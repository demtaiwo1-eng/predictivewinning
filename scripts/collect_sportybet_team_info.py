"""Capture public SportyBet team-information panels using ordinary headless Chrome.

This is a read-only public-page collector. It does not sign in, select odds, use
proxies, evade access controls, or submit bets. The match route is built from
fixture metadata and validated against the exact sr:match identifier.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from predictivewinning.sportybet_team_info import build_team_info_record, parse_form_card

LIST_URL = "https://www.sportybet.com/ng/sport/football"


def _slug_segment(value: str) -> str:
    raw = str(value or "").replace("´", "").replace("’", "").replace("'", "")
    ascii_value = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", ascii_value).strip("_")


def build_match_url(fixture: dict) -> str:
    """Build the public detail route and preserve the feed's exact SR match key."""
    event_id = str(fixture.get("event_id") or "")
    if not re.fullmatch(r"sr:match:\d+", event_id):
        raise ValueError("Fixture event_id must be an exact sr:match identifier")
    segments = [
        fixture.get("country"),
        fixture.get("league"),
        "{}_vs_{}".format(fixture.get("home", ""), fixture.get("away", "")),
    ]
    slugs = [_slug_segment(item) for item in segments]
    if any(not item for item in slugs):
        raise ValueError("Fixture country, league and team names are required for the public match route")
    return "{}/{}/{}".format(LIST_URL, "/".join(slugs), event_id)


def _form_cards_by_side(driver) -> tuple[list[dict], list[dict], list[dict], str]:
    """Use visible card nodes and their ancestor classes; never assume score venue."""
    from selenium.webdriver.common.by import By

    home, away, unassigned = [], [], []
    mapping_method = "ancestor_class"
    elements = driver.find_elements(By.CSS_SELECTOR, ".sr-last-matches__match")
    for element in elements:
        side = None
        for level in range(1, 9):
            try:
                parent = element.find_element(By.XPATH, "./ancestor::*[{}]".format(level))
            except Exception:
                break
            classes = (parent.get_attribute("class") or "").casefold()
            if "srm-left" in classes or re.search(r"(^|[-_\s])left($|[-_\s])", classes):
                side = "home"
                break
            if "srm-right" in classes or re.search(r"(^|[-_\s])right($|[-_\s])", classes):
                side = "away"
                break
        target = home if side == "home" else away if side == "away" else unassigned
        card_text = element.get_attribute("textContent") or element.text
        provider_match_id = element.get_attribute("data-sr-match-id")
        parsed = parse_form_card(card_text, order=len(target), provider_match_id=provider_match_id)
        if parsed:
            target.append(parsed)
    if not home and not away and unassigned:
        mapping_method = "unassigned_no_verified_side_marker"
    elif not elements:
        mapping_method = "no_recent_form_cards_found"
    return home, away, unassigned, mapping_method


def _capture_fixture(driver, fixture: dict, timeout: int = 8) -> dict:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    requested_url = build_match_url(fixture)
    driver.get(requested_url)
    WebDriverWait(driver, timeout).until(
        lambda current: current.find_elements(By.CSS_SELECTOR, ".m-eventDetail")
    )
    detail_nodes = driver.find_elements(By.CSS_SELECTOR, ".m-eventDetail")
    panel_nodes = driver.find_elements(
        By.CSS_SELECTOR,
        ".sr-lmt-plus-1-headtohead, .sr-lmt-plus-1-lineups, "
        ".sr-lmt-0-ms2-league-position-form__wrapper",
    )
    if not detail_nodes:
        raise ValueError("The public match-detail header did not load")
    if not panel_nodes:
        try:
            WebDriverWait(driver, min(2, timeout)).until(
                lambda current: current.find_elements(
                    By.CSS_SELECTOR,
                    ".sr-lmt-plus-1-headtohead, .sr-lmt-plus-1-lineups, "
                    ".sr-lmt-0-ms2-league-position-form__wrapper",
                )
            )
        except Exception:
            pass
        panel_nodes = driver.find_elements(
            By.CSS_SELECTOR,
            ".sr-lmt-plus-1-headtohead, .sr-lmt-plus-1-lineups, "
            ".sr-lmt-0-ms2-league-position-form__wrapper",
        )

    page_header = detail_nodes[0].text
    panel_available = bool(panel_nodes)
    panel_text = " ".join(node.text for node in panel_nodes if node.text)
    context_sections = {}
    for key, selector in {
        "head_to_head": ".sr-lmt-plus-1-headtohead",
        "lineups": ".sr-lmt-plus-1-lineups",
        "league_position_and_form": ".sr-lmt-0-ms2-league-position-form__wrapper",
    }.items():
        nodes = driver.find_elements(By.CSS_SELECTOR, selector)
        context_sections[key] = " ".join(node.text for node in nodes if node.text)
    home_form, away_form, unassigned_form, side_mapping = _form_cards_by_side(driver)

    record = build_team_info_record(
        fixture=fixture,
        source_url=driver.current_url,
        page_header=page_header,
        panel_text=panel_text,
        home_form=home_form,
        away_form=away_form,
        captured_at=datetime.now(timezone.utc).isoformat(),
        context_sections=context_sections,
    )
    record["page_header"] = " ".join(page_header.split())
    record["panel_available"] = panel_available
    record["panel_status"] = "available" if panel_available else "not_exposed_for_fixture"
    record["requested_url"] = requested_url
    record["resolved_url"] = driver.current_url
    record["form_card_count"] = {
        "home": len(home_form),
        "away": len(away_form),
        "unassigned": len(unassigned_form),
    }
    record["recent_form_unassigned"] = unassigned_form
    record["form_side_mapping_method"] = side_mapping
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
        "panel_available_count": 0,
        "panel_unavailable_count": 0,
        "recent_form_card_count": 0,
        "recent_form_provider_match_ids_count": 0,
        "records": [],
        "errors": [],
        "usage_policy": "context_only; recent-form cards have no visible dates or stable match IDs and are not model inputs or training labels",
        "wager_placed": False,
        "share_code_requested": False,
    }
    if not selected_fixtures:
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

        for fixture in selected_fixtures:
            event_id = str(fixture.get("event_id") or "")
            requested_url = None
            try:
                requested_url = build_match_url(fixture)
                record = _capture_fixture(driver, fixture)
                report["records"].append(record)
            except Exception as exc:
                report["errors"].append({
                    "event_id": event_id,
                    "event": "{} vs {}".format(fixture.get("home", ""), fixture.get("away", "")),
                    "requested_url": requested_url,
                    "current_url": getattr(driver, "current_url", None),
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:300],
                })
            if pause_seconds:
                time.sleep(max(0.0, float(pause_seconds)))

        report["captured_count"] = len(report["records"])
        report["panel_available_count"] = sum(bool(item.get("panel_available")) for item in report["records"])
        report["panel_unavailable_count"] = report["captured_count"] - report["panel_available_count"]
        report["recent_form_card_count"] = sum(
            len(item.get("recent_form", {}).get("home", [])) + len(item.get("recent_form", {}).get("away", []))
            for item in report["records"]
        )
        report["recent_form_provider_match_ids_count"] = sum(
            int(item.get("data_quality", {}).get("recent_form_provider_match_ids_present", 0))
            for item in report["records"]
        )
        if report["captured_count"] == 0:
            report["status"] = "unavailable"
        elif report["captured_count"] < report["fixture_count_requested"]:
            report["status"] = "partial"
        elif report["panel_available_count"] == 0:
            report["status"] = "page_records_only_no_team_info_panels"
        elif report["panel_available_count"] < report["captured_count"]:
            report["status"] = "captured_with_partial_team_info_coverage"
        else:
            report["status"] = "captured"
    except Exception as exc:
        report["status"] = "browser_unavailable_or_page_blocked"
        report["errors"].append({"error_type": type(exc).__name__, "error": str(exc)[:500]})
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
        "panel_available_count": report.get("panel_available_count", 0),
        "panel_unavailable_count": report.get("panel_unavailable_count", 0),
        "recent_form_card_count": report.get("recent_form_card_count", 0),
        "recent_form_provider_match_ids_count": report.get("recent_form_provider_match_ids_count", 0),
        "error_count": len(report.get("errors", [])),
        "output": str(output),
        "model_inputs_added": False,
        "error_samples": report.get("errors", [])[:3],
        "wager_placed": False,
    }, indent=2))


if __name__ == "__main__":
    main()
