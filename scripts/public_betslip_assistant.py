"""Capture a SportyBet Nigeria booking/share code from a visible public session.

The user manually selects markets and invokes SportyBet's own Book Bet action.
This script observes and captures only a code actually displayed by SportyBet.
It never logs in, chooses odds, places a wager, or clicks betting controls.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


CODE_RE = re.compile(
    r"(?:sharing\s+code|share\s+code|booking\s+code|booking\s+(?:id|number))"
    r"\s*[:#]?\s*([A-Z0-9]{6,8})\b",
    re.IGNORECASE,
)


def extract_code(text: str, url: str = "") -> str | None:
    """Accept only a labelled code or SportyBet's shareCode URL parameter."""
    for candidate in parse_qs(urlparse(url).query).get("shareCode", []):
        if re.fullmatch(r"[A-Z0-9]{6,8}", candidate, re.IGNORECASE):
            return candidate.upper()
    match = CODE_RE.search(text or "")
    return match.group(1).upper() if match else None


def visible_page_state(driver) -> dict:
    body = driver.find_element(By.TAG_NAME, "body").text
    controls = driver.execute_script("""
        return Array.from(document.querySelectorAll(
          'button,[role="button"],a,[aria-label]'
        ))
          .filter(e => e.getClientRects().length)
          .map(e => ({
            text: (e.innerText || '').trim(),
            aria: (e.getAttribute('aria-label') || '').trim()
          }))
          .filter(x => x.text || x.aria)
          .slice(0, 300);
    """)
    return {
        "url": driver.current_url,
        "title": driver.title,
        "body_text": body[:60000],
        "visible_controls": controls,
    }


def run(url: str, output: Path, wait_seconds: int = 900) -> dict:
    options = Options()
    options.add_argument("--window-size=1440,1000")
    # Ordinary visible Chrome only: no stealth, proxy, or fingerprint changes.
    driver = webdriver.Chrome(options=options)
    try:
        driver.get(url)
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState")
            in ("interactive", "complete")
        )
        print("\nSportyBet is open in visible Chrome.")
        print("1. Select and review the markets in SportyBet.")
        print("2. Open the betslip and manually use SportyBet's 'Book Bet' action.")
        print("   Do NOT choose 'Place Bet'.")
        print("3. Leave the page open; this script will detect the displayed code.")
        print(f"Waiting up to {wait_seconds} seconds...")

        deadline = time.monotonic() + max(1, wait_seconds)
        last_state = None
        captured = None
        while time.monotonic() < deadline:
            last_state = visible_page_state(driver)
            captured = extract_code(last_state["body_text"], last_state["url"])
            if captured:
                break
            time.sleep(2)

        if last_state is None:
            last_state = visible_page_state(driver)

        payload = {
            "source": "SportyBet Nigeria visible public page",
            "source_url": last_state["url"],
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "title": last_state["title"],
            "sportybet_booking_code": captured,
            "booking_code_status": (
                "captured_from_sportybet_visible_page"
                if captured else "not_generated_or_not_visible_before_timeout"
            ),
            "requires_manual_market_selection": True,
            "requires_user_to_invoke_sportybet_book_bet": True,
            "wager_placed_by_script": False,
            "login_performed_by_script": False,
            "visible_page_text": last_state["body_text"],
            "visible_controls": last_state["visible_controls"],
            "note": (
                "Captured only from a labelled sharing/booking code or SportyBet "
                "shareCode URL parameter. No code is fabricated."
            ),
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return payload
    finally:
        driver.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Capture a genuine SportyBet booking/share code."
    )
    parser.add_argument("--url", default="https://www.sportybet.com/ng/")
    parser.add_argument("--output", default="data/public-betslip-capture.json")
    parser.add_argument("--wait-seconds", type=int, default=900)
    args = parser.parse_args()
    result = run(args.url, Path(args.output), args.wait_seconds)
    print(json.dumps({
        "sportybet_booking_code": result["sportybet_booking_code"],
        "booking_code_status": result["booking_code_status"],
        "source_url": result["source_url"],
        "output": args.output,
    }, indent=2))
