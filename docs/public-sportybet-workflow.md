# Public SportyBet selection workflow (no login)

SportyBet's public Nigeria site can be opened without signing in for public fixture browsing and selection preparation. PredictiveWinning therefore does not require credentials for this workflow.

Run:

```bash
python scripts/public_betslip_assistant.py
```

A visible Chromium window opens at SportyBet Nigeria. Manually choose the desired match markets. If SportyBet offers a booking/share-code action without login, invoke that action yourself. Return to the terminal and press Enter. The script saves visible page text and control labels and extracts a booking/share code only if it is visibly present in the captured page.

The assistant never logs in, clicks bet/place/confirm buttons, submits a wager, or fabricates a code. If no code is visible, the capture records that fact. Verify all selections and prices in SportyBet before use.
