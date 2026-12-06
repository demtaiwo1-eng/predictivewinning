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
python scripts/train_historical_model.py --input data/historical-results.csv --license-manifest data/data-license-manifest.json
\`\`\`

This writes a backtest report and a reusable \`data/historical-team-model.json\` artifact. The Flask endpoint \`POST /api/historical-model/predict\` accepts \`{"home_team":"Team A","away_team":"Team B"}\` and uses that artifact (override its path with \`HISTORICAL_MODEL_PATH\`). Backtests use chronological 60/20/20 splits; matches on the same date are predicted as a batch before that date's results update ratings, preventing same-day leakage. The final 20% is held out from calibration fitting.


## Independent event models: corners, cards and first-half goals

A separate competition-scoped model now estimates corner rates, card rates and first-half goal rates from their own historical labels. It does not infer corners/cards from full-time xG. Training uses chronological 60/20/20 partitions, same-date batch predictions to prevent leakage, market-specific sigmoid calibration, and untouched final-test Brier/log-loss/ECE reports by competition.

Prepare a CSV containing `date,competition,home_team,away_team` plus the available pairs `home_corners,away_corners`, `home_cards,away_cards`, and `half_time_home_goals,half_time_away_goals`. Then run:

```bash
python scripts/train_independent_event_model.py --input data/licensed-event-results.csv --license-manifest data/data-license-manifest.json
```

This creates `data/independent-event-model.json` and `data/independent-event-report.json`. The API endpoint `POST /api/independent-event-model/predict` accepts `competition`, `home_team` and `away_team`; its `model_inputs` can be passed to the market probability engine. `predictivewinning.markets` now uses independently estimated corners/cards/first-half rates and uses calibrated line probabilities when present. Unknown or missing rates fail closed.

**Data gate:** no sufficiently large dataset has yet been verified as licensed for this product's intended deployment across all SportyBet competitions. Public datasets with CC-BY-NC or non-commercial restrictions must not be used for commercial training. See [the independent event model documentation](docs/independent-event-model.md) for current licence findings and the required data contract. No real-world event-model backtest is claimed until a permitted dataset is imported and trained.


Choose `use_scope` as `private_noncommercial` or `commercial_public` in the licence manifest. A private non-commercial workflow requires explicit non-commercial, ML-training and derived-model deployment permission; a commercial/public workflow additionally requires explicit commercial permission. This prevents assuming the project's intended use.


### First five minutes: Goal / No Goal

A separate binary model now estimates whether at least one goal (including an own goal) occurs in the first 300 seconds of the first half. It uses actual event timestamps rather than full-time or half-time goal averages. The non-commercial research workflow downloads the CC BY 4.0 Wyscout/Pappalardo event archive, extracts first-five-minute labels, trains/calibrates chronologically, reports untouched test metrics, and publishes the model/report artifacts to the feature branch:

- Collector: `scripts/collect_wyscout_first5.py`
- Workflow: `.github/workflows/first-five-minute-model.yml`
- Manifest/attribution: `docs/wyscout-noncommercial-license-manifest.json`
- Market: `first_5_minutes_goal`, selections `Yes` / `No`

Coverage is a historical pilot across seven competitions (about 1,941 matches), not all SportyBet leagues. The model withholds a prediction unless the competition has 100 labelled matches and each named team has at least five relevant home/away observations. It does not guarantee a goal or no goal. The data is used for private non-commercial research with CC BY attribution.


### Latest non-commercial collection result

The automated combined collector/trainer completed and published a model/report from 15,906 match rows: 2,996 first-five goal/no-goal labels, 2,466 corner-stat rows, 2,466 card-stat rows and 2,636 half-time score rows. Raw files are not committed.

**Live first-five status: blocked by the quality gate.** The old Wyscout league holdouts are stale (latest May 2018); the current open-matchday first-five test samples are only 17–23 matches in the top leagues. No competition currently passes the 50-match, baseline-improvement, calibration-error and 365-day freshness requirements. Research estimates are available through the model endpoint, but the Yes/No probability is withheld from the live booking-selection engine until recent evidence passes.


## Production web deployment

The Flask app is WSGI-ready. On Render, create a **Web Service** connected to this repository and branch, set the build command to `pip install -r requirements.txt`, and the start command to `gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60 app:app`. The included `Procfile` provides the same start command on platforms that read it. Verify `/health` and `/api/status` after deployment.

The event-model artifact is refreshed using the current open-matchday dataset; the latest successful refresh contains 15,906 merged match rows and first-five labels through 2026-12-05. The exact first-five market currently has **zero live-eligible competitions**. It remains research-only until fresh, sufficiently large out-of-sample samples beat the base-rate baseline and pass calibration checks.

**Persistence limitation:** the prediction audit trail currently writes to the app's local filesystem. On ephemeral hosting such as a standard Render web service, that history can be lost on redeploy/restart. Configure a persistent database/storage layer before treating the audit trail as durable. Do not store betting credentials or wallet data in this app.
