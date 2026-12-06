# PredictiveWinning

Football research dashboard for probability estimates, bookmaker-market comparison, accumulator arithmetic and auditable prediction records.

## Local setup

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. Run tests with `pytest -q`.

## Server-side SportyBet observer

PredictiveWinning includes a headless Selenium worker that runs on a remote Linux runner, not on the user's phone or desktop:

```bash
python scripts/sportybet_headless_worker.py --wait-seconds 180
```

The GitHub Actions workflow `.github/workflows/sportybet-headless-observer.yml` can run it remotely through **Actions → SportyBet headless booking-code observer → Run workflow**. The output is uploaded as a short-lived workflow artifact.

The worker observes the public SportyBet page and captures a sharing/booking code only if SportyBet itself has generated and exposed one. It does not log in, place a wager, bypass anti-bot controls, or fabricate a code.

**Current limitation:** this is a remote headless page observer, not yet an end-to-end automatic slip builder. SportyBet's live JavaScript interface and permitted market-selection / Book Bet interaction have not been verified in this environment. The worker deliberately does not guess selectors or click market controls. It will report when the page is unavailable or no code is present. It also does not currently ingest live fixtures or odds automatically.

## Prediction model limitations

The non-1X2 market engine requires independently estimated rates for the relevant market (goals, corners, cards or half markets). The existing shortlist builder consumes a fresh, verified fixture/odds snapshot; it does not yet collect or validate those inputs from SportyBet. Calibration and walk-forward backtesting are required before treating probabilities as decision-grade.

Accumulator multiplication is only an independence baseline and can be wrong when legs are correlated. No system can guarantee a winning prediction or booking code.

18+ only. Research and education, not guaranteed betting advice. Never stake money you cannot afford to lose.
