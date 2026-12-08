"""Visible, standard-Chrome observer for public SportyBet pages.

No stealth plugins, fingerprint spoofing, proxy rotation, CAPTCHA bypass,
login automation, or bet-placement controls. It records visible observations
for human verification; it does not guess the page's underlying market schema.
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

ODDS_RE = re.compile(r"(?<![\d.])([1-9]\d{0,2}\.\d{2})(?![\d.])")


def observe(url: str, output: Path, wait_seconds: int = 900) -> dict:
    options = Options()
    options.add_argument("--window-size=1440,1000")
    # Use installed Chrome's normal defaults and a visible browser window.
    driver = webdriver.Chrome(options=options)
    try:
        driver.get(url)
        WebDriverWait(driver, 30).until(
            lambda d: d.execute_script("return document.readyState") in ("interactive", "complete")
        )
        print("SportyBet opened in a normal visible Chrome window.")
        print("Browse fixtures and markets manually. Do not log in or place a bet.")
        input("Press ENTER when the fixture/market page you want to inspect is visible: ")

        body = driver.find_element(By.TAG_NAME, "body").text
        visible = driver.execute_script("""
          return Array.from(document.querySelectorAll('body *'))
            .filter(e => {
              const r=e.getBoundingClientRect(), s=getComputedStyle(e);
              return r.width>0 && r.height>0 && s.visibility!=='hidden' &&
                     s.display!=='none' && e.children.length===0;
            })
            .map(e => ({
              tag:e.tagName.toLowerCase(),
              text:(e.innerText || e.textContent || '').trim(),
              aria:e.getAttribute('aria-label') || '',
              role:e.getAttribute('role') || ''
            }))
            .filter(x => x.text || x.aria)
            .slice(0, 2500);
        """)
        candidates = []
        for line_no, line in enumerate(body.splitlines(), start=1):
            for match in ODDS_RE.finditer(line):
                candidates.append({
                    "line_number": line_no,
                    "visible_line": line.strip()[:300],
                    "decimal_price_candidate": float(match.group(1)),
                    "needs_human_market_fixture_mapping": True,
                })
        payload = {
            "source_url": driver.current_url,
            "page_title": driver.title,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "browser_mode": "normal_visible_chrome",
            "login_used": False,
            "bet_placement_attempted": False,
            "visible_text": body[:100000],
            "visible_leaf_observations": visible,
            "decimal_price_candidates": candidates,
            "candidate_count": len(candidates),
            "important": (
                "Price candidates are raw visible text matches only. They are not verified odds, "
                "fixtures, or market selections until a human maps and confirms them. "
                "Do not pass this raw capture directly to the prediction shortlist builder."
            ),
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload
    finally:
        driver.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://www.sportybet.com/ng/")
    parser.add_argument("--output", default="data/sportybet-market-observations.json")
    parser.add_argument("--wait-seconds", type=int, default=900)
    args = parser.parse_args()
    result = observe(args.url, Path(args.output), args.wait_seconds)
    print(json.dumps({k: v for k, v in result.items() if k not in {"visible_text", "visible_leaf_observations"}}, indent=2))
