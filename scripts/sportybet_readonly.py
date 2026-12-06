"""Optional read-only Chromium/Selenium page inspection.

This does not sign in, place bets, bypass controls, or promise access to live odds.
Use only pages and data collection methods permitted by the site terms.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options


def inspect(url: str, output: Path):
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1440,1100")
    driver = webdriver.Chrome(options=options)
    try:
        driver.get(url)
        driver.implicitly_wait(8)
        payload = {
            "url": driver.current_url,
            "title": driver.title,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "page_text": driver.find_element("tag name", "body").text[:30000],
            "note": "Raw public page text only; markets and prices require independent verification."
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload
    finally:
        driver.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://www.sportybet.com/ng/")
    parser.add_argument("--output", default="data/sportybet-page.json")
    args = parser.parse_args()
    result = inspect(args.url, Path(args.output))
    print(json.dumps({k: v for k, v in result.items() if k != "page_text"}, indent=2))
