"""Public, no-login SportyBet selection assistant.

Opens the public Nigeria site in a visible browser. The user manually chooses
markets and, if desired, invokes SportyBet's own share/booking-code control.
This script never logs in, clicks bet/place/confirm controls, or submits a wager.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


CODE_PATTERNS = [
    re.compile(r"(?:booking|share)\s*code\s*[:#]?\s*([A-Z0-9-]{5,24})", re.I),
    re.compile(r"(?:booking|share)\s*(?:ID|number)\s*[:#]?\s*([A-Z0-9-]{5,24})", re.I),
]


def extract_code(text: str) -> str | None:
    for pattern in CODE_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def run(url: str, output: Path, wait_seconds: int = 900) -> dict:
    options = Options()
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1440,1000")
    driver = webdriver.Chrome(options=options)
    try:
        driver.get(url)
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState") in ("interactive", "complete")
        )
        print("\nSportyBet public page opened. No account login is requested.")
        print("Choose your match markets manually in the public site.")
        print("When ready, use SportyBet's own booking/share-code option if available.")
        input("Press ENTER here after your selections (and optional share code) are visible: ")
        body_text = driver.find_element(By.TAG_NAME, "body").text
        # Save visible text and link/button labels as evidence, not as fabricated market data.
        controls = driver.execute_script("""
            return Array.from(document.querySelectorAll('button,[role=button],a'))
              .map(e => (e.innerText || e.getAttribute('aria-label') || '').trim())
              .filter(Boolean).slice(0, 250);
        """)
        payload = {
            "source_url": driver.current_url,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "title": driver.title,
            "login_required_by_this_tool": False,
            "visible_page_text": body_text[:50000],
            "visible_control_labels": controls,
            "sportybet_booking_code": extract_code(body_text),
            "booking_code_status": "captured_from_visible_sportybet_page" if extract_code(body_text)
                else "not_visible_in_captured_page; do not invent one",
            "note": "Selections were made manually by the user on SportyBet. This tool did not submit or place a bet.",
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload
    finally:
        driver.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://www.sportybet.com/ng/")
    parser.add_argument("--output", default="data/public-betslip-capture.json")
    parser.add_argument("--wait-seconds", type=int, default=900,
                        help="Reserved for future unattended wait; current flow waits for ENTER.")
    args = parser.parse_args()
    result = run(args.url, Path(args.output), args.wait_seconds)
    print(json.dumps({k: v for k, v in result.items() if k != "visible_page_text"}, indent=2))
