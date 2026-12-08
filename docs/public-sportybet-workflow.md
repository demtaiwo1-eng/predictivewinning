# Public SportyBet booking-code workflow (no login)

PredictiveWinning uses the public SportyBet Nigeria page in ordinary visible Chrome. No account credentials are required by this helper.

## Run

```bash
pip install -r requirements.txt
python scripts/public_betslip_assistant.py --wait-seconds 900
```

## Steps

1. The script opens SportyBet Nigeria in a visible Chrome window.
2. Review the proposed selections in PredictiveWinning, then manually select the markets on SportyBet.
3. Open the SportyBet betslip and use SportyBet's own **Book Bet** action to reserve/share the slip. Do not choose **Place Bet**.
4. Leave the page open. The script watches the visible page and its URL for the code SportyBet generates.
5. The result is saved to `data/public-betslip-capture.json`.

SportyBet describes a booking code as a way to transfer a betslip between devices. Its page labels the generated value as **Sharing Code**. A booking-code reservation is not the same as placing a wager; the site itself notes that the bet is valid only after it is placed online or authorized in a betting shop.

The helper captures only a value explicitly labelled as a sharing/booking code or present in SportyBet's `shareCode` URL parameter. If SportyBet does not generate or expose a code before the timeout, the output remains null. It does not guess, fabricate, or recycle a code.

## Safety and scope

- No login, credentials, deposits, stake entry, or wager placement.
- No automated market clicking; the user reviews and chooses each selection.
- No stealth mode, fingerprint spoofing, proxy rotation, CAPTCHA bypass, or paid browser automation.
- Uses standard visible Selenium/Chrome only.
- Review the loaded selections and current odds on SportyBet; odds can change.
