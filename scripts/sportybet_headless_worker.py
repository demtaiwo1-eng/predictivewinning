"""Server-side, headless SportyBet page observer.

Runs on a server/CI runner, not the user's phone or desktop. It can capture a
booking/share code only after SportyBet has generated and exposed one. This
initial worker intentionally does not guess undocumented market selectors or
click selection / wager controls: those must be verified against the live
SportyBet DOM and permitted integration route before automating selection.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


def extract_code(response: dict | None = None, request_path: str = "", http_status: int | None = None) -> str | None:
    """Accept only a successful response from SportyBet's actual share endpoint.

    Visible homepage copy such as "a booking code enables..." is explanatory
    text, not a generated code. The observer does not generate a betslip, so
    normal page text and URL parameters are never treated as booking codes.
    """
    if request_path.split("?", 1)[0].rstrip("/") != "/orders/share":
        return None
    if http_status != 200 or not isinstance(response, dict):
        return None
    if str(response.get("bizCode")) != "10000":
        return None
    data = response.get("data")
    if not isinstance(data, dict):
        return None
    code = str(data.get("shareCode") or "").strip().upper()
    return code if re.fullmatch(r"[A-Z0-9]{6,12}", code) else None


def build_driver() -> webdriver.Chrome:
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1440,1200")
    options.add_argument("--disable-gpu")
    # No stealth patches, proxy rotation, fingerprint spoofing or CAPTCHA handling.
    return webdriver.Chrome(options=options)


def read_page(driver) -> dict:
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
      .slice(0, 400);
    """)
    return {
        "url": driver.current_url,
        "title": driver.title,
        "body_text": body[:80000],
        "controls": controls,
    }


def run(url: str, output: Path, wait_seconds: int = 180) -> dict:
    started = datetime.now(timezone.utc)
    payload = {
        "source": "SportyBet Nigeria",
        "started_at": started.isoformat(),
        "source_url": url,
        "execution_mode": "server_side_headless_chromium",
        "user_browser_required": False,
        "login_performed": False,
        "wager_placed": False,
        "booking_code": None,
        "status": "starting",
        "limitations": [
            "This worker does not log in or place wagers.",
            "It does not bypass anti-bot controls or access restrictions.",
            "Automatic market selection is disabled until SportyBet's live public DOM and permitted interaction flow are verified.",
            "This passive observer does not create a betslip or call the share endpoint.",
            "A code is accepted only from a successful /orders/share response with bizCode 10000 and data.shareCode.",
            "Generic page copy and URL query parameters are never treated as generated booking codes.",
        ],
    }
    driver = None
    try:
        driver = build_driver()
        driver.set_page_load_timeout(45)
        driver.get(url)
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState")
            in ("interactive", "complete")
        )
        deadline = time.monotonic() + max(1, wait_seconds)
        page = None
        while time.monotonic() < deadline:
            page = read_page(driver)
            # Passive homepage observation cannot create a share code.
            # Never infer one from generic page text or URL parameters.
            time.sleep(2)
        if page is None:
            page = read_page(driver)
        if payload["booking_code"] is None:
            body = page["body_text"].lower()
            if "enable javascript" in body or len(body.strip()) < 80:
                payload["status"] = "site_content_not_available_to_headless_worker"
            else:
                payload["status"] = "passive_observer_no_share_request_made"
        payload.update({
            "source_url": page["url"],
            "page_title": page["title"],
            "visible_text": page["body_text"],
            "visible_controls": page["controls"],
            "finished_at": datetime.now(timezone.utc).isoformat(),
        })
    except (TimeoutException, WebDriverException) as exc:
        payload.update({
            "status": "browser_or_site_access_error",
            "error": str(exc)[:2000],
            "finished_at": datetime.now(timezone.utc).isoformat(),
        })
    finally:
        if driver is not None:
            driver.quit()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.getenv("SPORTYBET_URL", "https://www.sportybet.com/ng/"))
    parser.add_argument("--output", default="data/headless-sportybet-capture.json")
    parser.add_argument("--wait-seconds", type=int, default=180)
    args = parser.parse_args()
    result = run(args.url, Path(args.output), args.wait_seconds)
    print(json.dumps({
        "status": result["status"],
        "booking_code": result["booking_code"],
        "source_url": result.get("source_url"),
        "output": args.output,
    }, indent=2))
