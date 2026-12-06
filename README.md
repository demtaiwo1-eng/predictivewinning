# PredictiveWinning

Football research dashboard for probability estimates, bookmaker-market comparison, accumulator arithmetic and auditable prediction records.

## Local setup

Requires Python 3.10+.

\`\`\`bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
\`\`\`

Open http://127.0.0.1:5000. Run tests with \`pytest -q\`.

## Server-side SportyBet live integration

A server-side HTTP adapter now reads SportyBet Nigeria's public-web fixtures, non-result markets and odds, then can request a genuine share/booking code for exact model-approved selections. It does not need the user's browser, phone, or local Chrome.

Capture a live fixture/market snapshot:

\`\`\`bash
python scripts/sportybet_live_pipeline.py --output data/sportybet-live-snapshot.json
\`\`\`

Prepare a JSON file containing exact SportyBet event/market/specifier/outcome IDs and independent model probabilities, then request a share code:

\`\`\`bash
python scripts/sportybet_live_pipeline.py --selections data/model-approved-selections.json --book
\`\`\`

The pipeline re-fetches current fixtures and validates each event is upcoming, the exact market and outcome are still active, the current price is at least 2.80, the model probability is valid, expected value is positive, and the selection is not H/D/A or a duplicate. It stops without booking if any check fails. The only write operation is SportyBet's non-staking share-code reservation route; no login, stake, wallet, payment, or Place Bet operation exists. Booking POST is single-attempt and never auto-retried.

The GitHub Actions workflow \`.github/workflows/sportybet-live-pipeline.yml\` captures the public feed remotely every 30 minutes and on manual dispatch. The artifact is retained for 3 days.

**Important API limitation:** SportyBet does not publish an official third-party developer API. This adapter uses undocumented public-web endpoints reported by independent projects. They are unsupported and may change or be blocked. It uses ordinary HTTP, modest request pacing, and no stealth, proxies, CAPTCHA workarounds, or access-control bypass. If the upstream rejects access, the workflow reports an error and stops.

## Prediction-model limitation

The feed provides fixture, market and odds data. It does not provide independent xG/corners/cards estimates or a calibrated probability model. The existing Poisson engine still requires independent model inputs; this integration deliberately refuses to invent probabilities from SportyBet's own odds. Historic data, calibration and walk-forward backtesting remain necessary before fully automatic candidate generation is trustworthy.

Accumulator multiplication is only an independence baseline and can be wrong when legs are correlated. No system guarantees a winning prediction or booking code.

18+ only. Research and education; betting involves financial risk. Never stake money you cannot afford to lose.


## Historical team model and calibration

The repository now includes a chronological historical team-strength model using home/away scoring and conceding history, recency weighting, opponent-adjusted Elo, Poisson goal probabilities and sigmoid calibration. It evaluates Over 1.5/2.5/3.5 and BTTS Yes. It does not pretend to model corners, cards or first-half markets without their own labelled datasets.

Prepare a licensed CSV with \`date,home_team,away_team,home_goals,away_goals\`, then run:

\`\`\`bash
python scripts/train_historical_model.py --input data/historical-results.csv
\`\`\`

This writes a backtest report and a reusable \`data/historical-team-model.json\` artifact. The Flask endpoint \`POST /api/historical-model/predict\` accepts \`{"home_team":"Team A","away_team":"Team B"}\` and uses that artifact (override its path with \`HISTORICAL_MODEL_PATH\`). Backtests use chronological 60/20/20 splits; matches on the same date are predicted as a batch before that date's results update ratings, preventing same-day leakage. The final 20% is held out from calibration fitting.
