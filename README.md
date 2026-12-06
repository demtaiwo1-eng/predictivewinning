# PredictiveWinning

Football research dashboard for probability estimates, bookmaker-market comparison, accumulator arithmetic and auditable prediction records.

## First implementation
- Responsive Flask dashboard.
- Poisson goal model for 1X2, totals, BTTS and double-chance probabilities.
- Implied-probability, expected-value and accumulator-odds calculations.
- Local JSONL prediction audit trail.
- Optional read-only Chromium/Selenium public-page inspection.
- Unit tests for core probability invariants.

## Local setup
Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. Run tests with `pytest -q`.

Optional read-only SportyBet page inspection (requires Chromium/Chrome and a compatible Selenium driver):

```bash
python scripts/sportybet_readonly.py --url https://www.sportybet.com/ng/ --output data/sportybet-page.json
```

The browser collector does not sign in, bypass bot protections, place bets or interact with a betslip. If access is blocked or requires authentication, stop and use manually verified prices or user-provided screenshots.

## Important model limitations
Expected-goal inputs must be supported by verified data. The dashboard's starting values are illustrative, not actual forecasts. This first release does not yet ingest validated fixtures, standings, injuries, lineups, historical xG or current SportyBet prices. Calibration and walk-forward backtesting are required before using forecasts as decision-grade research.

Accumulator multiplication is a naive independence baseline and is not valid for correlated selections. A 10,000+ accumulator is exceptionally high risk. No system can guarantee a perfect prediction or winnings.

## Booking codes
Only SportyBet can generate a valid booking code from its current betslip. PredictiveWinning can prepare a transparent selection list; it will not fabricate a code or claim a wager has been placed.

18+ only. Research and education, not guaranteed betting advice. Never stake money you cannot afford to lose.

## Public SportyBet selections (no login)

The public no-login workflow is documented in [docs/public-sportybet-workflow.md](docs/public-sportybet-workflow.md). Run:

```bash
python scripts/public_betslip_assistant.py
```

This opens a visible Chromium browser on SportyBet Nigeria so the user can manually select public markets and use SportyBet's own share/booking-code control if available. It captures visible page text and extracts a code only if SportyBet visibly displays one. It does not sign in, place a bet, or click bet confirmation controls.


### Visible SportyBet market observation (no login)

Run \`python scripts/sportybet_market_observer.py\` to open the public site in ordinary visible Chrome. Browse fixtures/markets manually and press ENTER to save visible page observations. The output marks decimal-looking strings as unverified candidates; human review must map each price to its exact event and market before analysis. No stealth/fingerprint spoofing, proxy rotation, CAPTCHA bypass, login automation, or bet placement is used. See [docs/sportybet-market-observation.md](docs/sportybet-market-observation.md).
