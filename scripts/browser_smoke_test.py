"""Real Chromium smoke test for the local PredictiveWinning web app.

This replaces dependence on a hosted browser-capture service. It only exercises
the app's own pages and local API; it never contacts SportyBet or places bets.
"""
from __future__ import annotations

import threading
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from werkzeug.serving import make_server

from app import app


def main() -> None:
    server = make_server("127.0.0.1", 0, app)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1440,1000")

    driver = None
    try:
        driver = webdriver.Chrome(options=options)
        wait = WebDriverWait(driver, 20)

        driver.get(f"http://127.0.0.1:{port}/")
        wait.until(EC.title_contains("PredictiveWinning"))
        assert "Match probability lab" in driver.page_source
        assert driver.find_element(By.ID, "analyse").is_displayed()

        # Exercise a real client-side interaction without relying on external data.
        driver.find_element(By.ID, "odds").send_keys("1.50, 2.00")
        driver.find_element(By.ID, "probs").send_keys("80, 60")
        driver.find_element(By.ID, "calc").click()
        result = wait.until(
            lambda d: d.find_element(By.ID, "accum").text
            if "Combined odds:" in d.find_element(By.ID, "accum").text
            else False
        )
        assert "Combined odds: 3.00" in result
        assert "48.0%" in result

        driver.get(f"http://127.0.0.1:{port}/dashboard")
        wait.until(EC.title_contains("Application Dashboard"))
        assert driver.find_element(By.ID, "gameSearch").is_displayed()
        assert driver.find_element(By.ID, "feed").is_displayed()
        assert driver.find_element(By.ID, "jackpot12Model").is_displayed()
        assert driver.find_element(By.ID, "jackpot12Approvals").is_displayed()
        wait.until(lambda d: "Checking final approval status…" not in d.find_element(By.ID, "jackpot12ApprovalStatus").text)
        wait.until(
            lambda d: (
                "No licensed and validated Jackpot 12 1X2 model artifact is installed."
                in d.find_element(By.ID, "jackpot12ModelStatus").text
                or "competitions have independently validated 1X2 models"
                in d.find_element(By.ID, "jackpot12ModelStatus").text
            )
            and "reviewed team aliases" in d.find_element(By.ID, "jackpot12ModelStatus").text
            )
        )
        wait.until(
            lambda d: "Checking worldwide fixture discovery…" not in d.find_element(By.ID, "jackpot12FixtureStatus").text
        )
        wait.until(
            lambda d: "Loading current fixture feed…" not in d.find_element(By.ID, "summary").text
        )
        driver.find_element(By.ID, "gameSearch").send_keys("nonexistent-smoke-query")
        wait.until(lambda d: "0 games found" in d.find_element(By.ID, "gameCount").text)

        # Exercise the complete user-entered cashout assessment in Chromium.
        driver.find_element(By.ID, "cashoutTicket").send_keys("SMOKE-4821")
        driver.find_element(By.ID, "cashoutObservedAt").send_keys(datetime.now(timezone.utc).isoformat())
        driver.find_element(By.ID, "cashoutOffer").send_keys("50")
        driver.find_element(By.ID, "cashoutPayout").send_keys("200")
        driver.find_element(By.ID, "cashoutSource").send_keys("independent smoke-test validation report")
        driver.find_element(By.ID, "cashoutJoint").send_keys("0.4")
        driver.find_element(By.ID, "cashoutValidated").click()
        driver.find_element(By.ID, "cashoutSubmit").click()
        assessment = wait.until(
            lambda d: d.find_element(By.ID, "cashoutResult").text
            if "Read-only assessment" in d.find_element(By.ID, "cashoutResult").text
            else False
        )
        assert "Estimated hold value: 80.00" in assessment
        assert "Cashout executed: no. Wager placed: no." in assessment

        driver.get(f"http://127.0.0.1:{port}/health")
        wait.until(lambda d: "PredictiveWinning" in d.page_source)
        print("PASS: Chromium loaded landing page and dashboard, verified Jackpot 12 model coverage status, calculated odds, filtered fixtures, completed a user-entered read-only cashout assessment, and reached /health.")
    finally:
        if driver is not None:
            driver.quit()
        server.shutdown()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
