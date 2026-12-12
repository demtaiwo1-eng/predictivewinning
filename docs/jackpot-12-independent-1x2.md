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
- The final chronological holdout is never used to tune the model or temperature.
- A competition is added to the runtime model artifact only if it passes sample, class-balance, freshness, log-loss, Brier and calibration-error checks.

## Current minimum evidence gates

- At least 200 labelled historical matches and 30 distinct match dates in the competition.
- At least 30 calibration observations, including all three outcomes.
- At least 50 untouched holdout matches, with at least 10 examples of each outcome.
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

## Not yet integrated

This engine is a separate research/training component. It is not yet connected to live fixture discovery, SportyBet market reconciliation, the Jackpot 12 dashboard, or final approval. Those stages must consume its competition-specific calibrated probabilities and continue to enforce exact event/market/outcome IDs, odds 2.00–4.00, price age at most 15 minutes and positive EV. The live provider restriction remains fail-closed. No selection or Jackpot 12 line is approved by this component alone.
