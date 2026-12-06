# Independent corners, cards and first-half model

This model is separate from the full-time goal model. It estimates home/away event rates from each competition's own prior match records, with home/away team attack and concession histories and recency weighting. It never converts full-time xG into corners or cards.

## Input schema

CSV fields: `date,competition,home_team,away_team` and independently observed pairs:
- `home_corners,away_corners`
- `home_cards,away_cards`
- `half_time_home_goals,half_time_away_goals`

A row may have missing labels for a particular feature; those labels are omitted from that feature's history and evaluation. A competition must have enough prior labelled observations before it can produce that feature's rates. The loader requires 200 match rows and 30 distinct dates overall; this is only a technical minimum, not evidence that a particular market is sufficiently reliable.

## Training and evaluation

Run:
```bash
python scripts/train_independent_event_model.py --input data/licensed-event-results.csv --license-manifest data/data-license-manifest.json
```

The script writes `data/independent-event-model.json` and `data/independent-event-report.json`. It uses chronological 60/20/20 partitions, predicts all matches on the same date before updating with any same-day outcomes, fits sigmoid calibrators on the middle partition, and evaluates raw and calibrated Brier score, log loss and 10-bin ECE on the final untouched partition. Metrics are reported by competition and market line. Calibration is omitted when the middle partition lacks both outcome classes or 30 observations.

## Live-market integration

The model artifact can be loaded by the service's `/api/independent-event-model/predict` endpoint. Its output contains independently estimated rates and calibrated probabilities for corners, cards and first-half goal totals. `predictivewinning.markets` consumes these inputs; missing rates or unsupported markets fail closed. The live fixture's competition and team names must match the training artifact exactly (or be mapped through a reviewed alias table) before the rates are usable.

## Licensing and coverage gate

Do not train/deploy on a dataset merely because it is downloadable. Verify rights for model training, commercial deployment, redistribution of derived model parameters, and attribution. Current public candidates are not yet cleared for this product:
- open-matchday states a non-commercial use limitation and has an `other` licence/disclaimer; unsuitable for commercial deployment without written permission. See [repository](https://github.com/oladeeayo/open-matchday).
- Gamblistics' published Hugging Face dataset card declares CC-BY-NC-4.0, which is non-commercial; unsuitable for commercial deployment without separate permission.
- StatsBomb Open Data is provided for research/genuine football analytics interest with attribution requirements; do not assume commercial deployment rights from its public availability.

The available evidence does not establish one sufficiently large, commercially licensed historical source covering all SportyBet competitions and all three target families. The training pipeline is ready for a licensed source, but no real-world model is claimed trained or validated until such data is supplied or permission is documented. A narrow historical sample can be useful for research, not universal league transfer.


The trainer refuses to run without a completed licence manifest confirming the declared use scope, ML training and derived-model deployment. Use `docs/data-license-manifest.example.json` as a template. Do not mark a permission `true` unless the provider terms or written permission explicitly support it.


Choose `use_scope` as `private_noncommercial` or `commercial_public` in the licence manifest. A private non-commercial workflow requires explicit non-commercial, ML-training and derived-model deployment permission; a commercial/public workflow additionally requires explicit commercial permission. This prevents assuming the project's intended use.
