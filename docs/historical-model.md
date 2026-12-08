# Historical team-strength model

## Data input and permissions

The training pipeline consumes a local CSV with these required columns:

\`\`\`csv
date,home_team,away_team,home_goals,away_goals
2024-08-16,Team A,Team B,2,1
\`\`\`

Optional match statistics: \`home_corners,away_corners,home_cards,away_cards\`. Missing values remain missing; this initial model does not fabricate corner/card estimates.

Use a source whose licence explicitly permits the intended private/commercial use and machine-learning training. Football-Data.co.uk offers useful free historical results and statistics, but its data page says its free spreadsheet data is intended for private individuals and not commercial or data-training products using automated bots/scrapers/AI. Do not automatically scrape or train on that source without written permission or an appropriate licence. This pipeline therefore requires a user-supplied licensed CSV and does not download historical data behind the user's back.

## Model

- Home/away split team scoring and conceding rates with exponential recency weighting.
- Opponent-strength adjustment using pre-match Elo ratings.
- Independent Poisson goal model for total-goal and BTTS probabilities.
- No bookmaker odds or post-match statistics are used as predictors.
- Corners, cards and first-half estimates are not emitted until separately validated statistical models and sufficient labelled data are implemented.

## Validation

\`scripts/train_historical_model.py\` sorts the matches chronologically and uses:
- First 60%: initial model history.
- Next 20%: out-of-sample chronological predictions used only to fit sigmoid probability calibrators.
- Final 20%: untouched chronological test set used to report raw and calibrated Brier score, log loss and 10-bin expected calibration error/reliability bins.

Every match is predicted before its score updates team ratings. Matches on the same calendar date are predicted as a batch before any same-day results update the model, preventing same-day leakage when kickoff times are absent. This prevents same-match and future-result leakage. Calibration is evaluated on a later untouched test slice, not on the data used to fit the calibrator.

Run:

\`\`\`bash
python scripts/train_historical_model.py --input data/historical-results.csv --license-manifest data/data-license-manifest.json --output data/historical-model-report.json
python scripts/train_historical_model.py --input data/historical-results.csv --license-manifest data/data-license-manifest.json --home "Team A" --away "Team B"
\`\`\`

The report must be reviewed for sample size, class balance and calibration stability by competition and season before probabilities are used for value screening. Good backtest metrics do not guarantee future performance. Do not treat a positive estimated EV as a guaranteed edge.


Training now requires a licence manifest. Copy `docs/data-license-manifest.example.json` to `data/data-license-manifest.json`, fill it with the provider's actual licence evidence, and set `commercial_use`, `machine_learning_training` and `derived_model_deployment` to `true` only where the provider terms or written permission explicitly allow each use. This is a recorded rights gate, not a legal opinion.


Choose `use_scope` as `private_noncommercial` or `commercial_public` in the licence manifest. A private non-commercial workflow requires explicit non-commercial, ML-training and derived-model deployment permission; a commercial/public workflow additionally requires explicit commercial permission. This prevents assuming the project's intended use.
