"""Read-only collector for SportyBet's public Code Hub shared betslips.

The page exposes community/recommended booking-code cards, not private account
bet histories. A code is a shareable slip, not proof that money was staked.
Only provider-displayed metadata is captured; no code is loaded, no login is
performed, and no betting control is clicked.
"""
from __future__ import annotations
import argparse, hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

DEFAULT_URL = "https://www.sportybet.com/ng/m/code-hub/codes?category=featured"
CODE_LINE = re.compile(r"^(?!FOLDS|ODDS|CORRECT)([A-Z0-9]{6,8})(?:\s+(\d+))?$", re.I)
FOLDS_RE = re.compile(r"\bFolds?\s*:?\s*(\d+)", re.I)
CORRECT_RE = re.compile(r"\bCorrect\s*:\s*(\d+)\s+of\s+(\d+)", re.I)
ODDS_RE = re.compile(r"\bOdds?\s*:?\s*([0-9][0-9,.]*(?:\.\d+)?[KkMm]?)", re.I)
PRICE_RE = re.compile(r"@\s*([0-9]+(?:\.[0-9]+)?)")

def _number(value: str) -> float | None:
    text = value.replace(",", "").strip()
    multiplier = 1.0
    if text[-1:].lower() == "k":
        multiplier, text = 1000.0, text[:-1]
    elif text[-1:].lower() == "m":
        multiplier, text = 1_000_000.0, text[:-1]
    try:
        result = float(text) * multiplier
        return result if result > 0 else None
    except ValueError:
        return None

def parse_code_hub_text(text: str, source_url: str = DEFAULT_URL,
                        captured_at: str | None = None) -> dict[str, Any]:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    heading_index = next((i for i, line in enumerate(lines)
                          if ("recommended football codes" in line.casefold() or line.casefold() == "code hub")), None)
    base = {"source": "SportyBet public Code Hub", "source_url": source_url,
            "captured_at": captured_at or datetime.now(timezone.utc).isoformat()}
    if heading_index is None:
        return {**base, "status": "code_hub_section_not_found", "cards": [],
                "card_count": 0,
                "warning": "The public Code Hub section was not visible; no data was inferred."}
    section = lines[heading_index + 1:]
    starts = []
    for i, line in enumerate(section):
        match = CODE_LINE.fullmatch(line)
        if match:
            starts.append((i, match.group(1).upper(), match.group(2)))
    cards = []
    for pos, (start, code, trailing_count) in enumerate(starts):
        end = starts[pos + 1][0] if pos + 1 < len(starts) else len(section)
        block = section[start:end]
        raw_text = "\n".join(block)
        folds_match, correct_match, odds_match = (
            FOLDS_RE.search(raw_text), CORRECT_RE.search(raw_text), ODDS_RE.search(raw_text))
        if not any((folds_match, correct_match, odds_match)):
            continue
        price_lines = []
        for i, line in enumerate(block):
            match = PRICE_RE.search(line)
            if match:
                price_lines.append({
                    "displayed_decimal_price": float(match.group(1)),
                    "context": " | ".join(block[max(0, i-1):min(len(block), i+3)]),
                    "verified_market_identity": False})
        correct = int(correct_match.group(1)) if correct_match else None
        total = int(correct_match.group(2)) if correct_match else None
        cards.append({
            "booking_code": code,
            "displayed_secondary_count": int(trailing_count) if trailing_count else None,
            "fold_count": int(folds_match.group(1)) if folds_match else None,
            "provider_reported_correct_count": correct,
            "provider_reported_settled_count": total,
            "provider_reported_correct_rate": correct / total if correct is not None and total else None,
            "displayed_combined_odds": _number(odds_match.group(1)) if odds_match else None,
            "price_observations": price_lines,
            "raw_card_text": raw_text,
            "stake_status": "unknown",
            "placed_bet_verified": False,
            "selection_outcomes_individually_verified": False,
            "source_type": "public_shared_betslip_card"})
    payload = {**base, "status": "captured" if cards else "no_public_code_cards_found",
        "cards": cards, "card_count": len(cards),
        "interpretation": {
            "shared_slip_is_not_proof_of_a_staked_bet": True,
            "correct_counts_are_provider_displayed_aggregates": True,
            "individual_leg_results_are_not_inferred": True,
            "private_account_history_accessed": False, "login_performed": False,
            "betting_controls_clicked": False, "wager_placed": False}}
    canonical = json.dumps(cards, sort_keys=True, separators=(",", ":"))
    payload["content_fingerprint"] = hashlib.sha256(canonical.encode()).hexdigest()
    return payload

def append_history(history_path: Path, snapshot: dict[str, Any]) -> bool:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = snapshot.get("content_fingerprint")
    if history_path.exists():
        for line in reversed(history_path.read_text(encoding="utf-8").splitlines()):
            if not line.strip():
                continue
            try:
                previous = json.loads(line)
            except json.JSONDecodeError:
                continue
            if previous.get("content_fingerprint") == fingerprint:
                return False
            break
    with history_path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(snapshot, ensure_ascii=False) + "\n")
    return True

def capture(url: str, wait_seconds: int = 45) -> dict[str, Any]:
    options = Options()
    options.page_load_strategy = "eager"
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1440,1200")
    driver = webdriver.Chrome(options=options)
    try:
        driver.set_page_load_timeout(min(wait_seconds, 35))
        try:
            driver.get(url)
        except TimeoutException:
            # Continue with the rendered page when third-party resources keep loading.
            pass
        WebDriverWait(driver, wait_seconds).until(
            lambda d: d.execute_script("return document.readyState") in ("interactive", "complete"))
        try:
            WebDriverWait(driver, wait_seconds).until(
                lambda d: len(d.find_element(By.TAG_NAME, "body").text.strip()) > 50)
        except TimeoutException:
            body = driver.find_element(By.TAG_NAME, "body").text
            result = parse_code_hub_text(body, driver.current_url)
            result["status"] = "browser_page_not_rendered"
            result["diagnostic"] = {
                "page_title": driver.title,
                "body_text_excerpt": body[:2000],
                "page_source_excerpt": driver.page_source[:3000],
                "note": "Standard headless Chrome did not render enough public page text. No evasion or alternate access was attempted."
            }
            return result
        body = driver.find_element(By.TAG_NAME, "body").text
        result = parse_code_hub_text(body, driver.current_url)
        if not result.get("cards"):
            result["diagnostic"] = {
                "page_title": driver.title,
                "body_text_excerpt": body[:2000],
                "note": "The page rendered, but the expected public Code Hub card section was not present."
            }
        return result
    finally:
        driver.quit()

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--input-text", type=Path,
                        help="Parse a saved rendered Code Hub page export instead of launching Chrome.")
    parser.add_argument("--source-url", default=DEFAULT_URL)
    parser.add_argument("--output", default="data/sportybet-code-hub.json")
    parser.add_argument("--history", default="data/sportybet-code-hub-history.jsonl")
    parser.add_argument("--wait-seconds", type=int, default=45)
    args = parser.parse_args()
    if args.input_text:
        result = parse_code_hub_text(args.input_text.read_text(encoding="utf-8"), args.source_url)
    else:
        result = capture(args.url, max(5, args.wait_seconds))
    output = Path(args.output); output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    appended = append_history(Path(args.history), result) if result["cards"] else False
    print(json.dumps({"status": result["status"], "card_count": result["card_count"],
        "settled_summary_count": sum(1 for c in result["cards"] if c["provider_reported_correct_count"] is not None),
        "history_appended": appended, "wager_placed": False}, indent=2))
    return 0 if result["status"] == "captured" else 2

if __name__ == "__main__":
    raise SystemExit(main())
