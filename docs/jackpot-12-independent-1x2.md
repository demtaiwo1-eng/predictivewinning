# Jackpot 12: independent 1X2 model

## Purpose

The Jackpot 12 workflow requires one independently estimated home/draw/away outcome for each of the 12 reconciled fixtures. The existing corners/cards/first-half event model is not a result-market model and must not be reused for 1X2. The new implementation is isolated in `predictivewinning/jackpot_1x2.py`.

## Model contract

- Inputs are settled historical scorelines: date, exact competition, home/away teams and observed home/away goals.
- Bookmaker odds, implied probabilities, community slips and future results are never model features or labels.
- Each competition is trained independently. No cross-league pooling or alias-based fallback is used by this first version.
- Rolling team attack/defence histories and Elo are updated chronologically. Every match on the same date is predicted before any result from that date updates the model.
- Scoreline probabilities are aggregated into home/draw/away probabilities.
- A single temperature parameter is fitted using only the middle chronological calibration partition.
- The final chronological test slice is evaluated prequentially: every match is predicted before its own result is applied, and all fixtures on the same date are predicted before that date's results update team state. Earlier settled test dates may update rolling team state for later test dates; no test result is used to tune model parameters or calibration temperature.
- A competition is added to the runtime model artifact only if it passes sample, class-balance, freshness, log-loss, Brier and calibration-error checks.

## Current minimum evidence gates

- At least 200 labelled historical matches and 30 distinct match dates in the competition.
- At least 30 calibration observations, including all three outcomes.
- At least 50 chronological prequential holdout matches, with at least 10 examples of each outcome.
- Latest labelled result no more than 365 days old.
- Calibrated holdout log loss and multiclass Brier score must both beat a training-outcome-rate baseline.
- Calibration must not worsen top-label ECE versus the raw model on the untouched holdout.

These are minimum evidence gates, not claims of predictive certainty. A synthetic test fixture can test code behavior but can never make a real competition eligible.

## Training

Use a source-specific licence manifest and an explicitly permitted historical scoreline CSV:

```bash
python scripts/train_jackpot_1x2_model.py \
  --input data/licensed-1x2-results.csv \
  --license-manifest data/1x2-source-license.json
```

The shared licence validator must confirm the declared use scope, machine-learning training and derived-model deployment permissions. Commercial/public deployment additionally requires explicit commercial permission. Public availability alone is not permission.

The report records each competition's evidence counts, split dates, outcome counts, freshness, raw/calibrated holdout metrics, baseline metrics and blocking reasons. Only eligible competition artifacts are placed under `models`; an unvalidated competition returns no calibrated 1X2 probabilities.

## Worldwide fixture discovery

Fixture discovery now resolves ESPN's public soccer league catalogue dynamically rather than relying on the original 14-league shortlist. ESPN's catalogue currently exposes 220 competition slugs; each is queried for the requested upcoming window. Known competitions retain reviewed canonical IDs. Unmapped leagues are still discovered and displayed under explicit `ESPN_...` research-only IDs; they cannot inherit a model from another competition. The discovery snapshot retains per-league counts, errors, source and capture time. ESPN supplies fixtures only, not bookmaker market IDs or odds.

## Fixture identity and downstream gates

The probability API now requires the supplied event ID to exist in the current fixture-discovery feed, the feed capture to be no more than 24 hours old, the event to remain scheduled, and the competition, home team, away team and timezone-aware kickoff to match exactly. Unknown IDs, stale feeds, team mismatches and kickoff mismatches are rejected before a model probability is returned.

The endpoint deliberately returns `exact_event_market_reconciled=false`, `current_odds_verified=false`, `positive_expected_value_calculated=false` and `final_approval=false`. The pure evaluator in `predictivewinning/jackpot_approval.py` now implements the downstream checks for exact provider event identity, exact 1X2 market ID, exact outcome ID, active market/outcome, modal model outcome, odds 2.00–4.00 inclusive, price capture age 0–15 minutes and positive EV. It also rejects mismatched teams/competition/kickoff and non-validated model cohorts. It does not fetch SportyBet data; only a verified provider snapshot may be passed to it. The live provider restriction remains fail-closed, so no current market can be approved until the provider feed is independently available again.

The offline scanner is `scripts/scan_jackpot_1x2.py` / `predictivewinning/jackpot_pipeline.py`. It reads saved fixture, model and SportyBet snapshots only; it makes no network calls. It requires a reviewed exact alias in `data/sportybet-competition-aliases.json` from the provider's country/tournament label to the canonical ESPN competition ID. That registry is intentionally empty until real provider labels can be observed and reviewed. It will not guess a league alias. It creates a Jackpot 12 line only when at least 12 unique fixtures independently pass every gate; otherwise the line is empty. The dashboard serves only fresh approval reports and rechecks both the report age and the underlying 15-minute price age.
