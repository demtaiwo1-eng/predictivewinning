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

OpenFootball competition labels are normalized to stable country-scoped IDs across seasons. Cross-source copies of the same fixture are preserved through import so the merge stage can combine agreeing observed labels and quarantine disagreements with provenance; they are not discarded prematurely by the importer. The Football Charts importer uses the same country-scoped IDs and accent-insensitive league names.

The training workflow writes the compact runtime model to `data/independent-event-model.json.gz.b64` (base64-encoded deterministic gzip JSON) and uploads the full `data/independent-event-report.json` as a workflow artifact rather than committing the report to the application branch. The production event-rate evaluation uses chronological 60/20/20 partitions: all matches on a date are predicted before same-day outcomes update the rolling state; earlier settled holdout dates may inform later dates, but the final holdout is not used for hyperparameter selection. Sigmoid calibrators are fit on the middle partition, and raw/calibrated Brier score, log loss and 10-bin ECE are evaluated by competition and market line. Calibration is omitted when the middle partition lacks both outcome classes or 30 observations. A separate research-only logistic/Poisson comparison uses a strict frozen chronological holdout; calibration and test labels never update its feature model and it cannot change production approvals.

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


## Reviewed dataset candidates (not imported)

- **Pappalardo & Massucco / Wyscout event dataset (CC BY 4.0):** 1,941 matches across seven competitions: the 2017/18 top five European domestic leagues, World Cup 2018 and Euro 2016. Its event schema includes corner sub-events, card tags and half-period markers, so it is a promising attribution-compliant pilot source. It is nevertheless one historical season and does not cover most SportyBet competitions or current team form; it is not sufficient as the sole production training corpus. See the [Nature data descriptor](https://www.nature.com/articles/s41597-019-0247-7) and [Figshare collection](https://doi.org/10.6084/m9.figshare.c.4415000.v5).
- **Sports Data Vault football archive:** its public catalogue reports 76,801 matches across 1,404 competitions since August 2025, with 23,437 matches having statistics. Its terms license purchased files for the purchaser's own research/internal analysis and prohibit re-hosting; the provider also says it is not affiliated with or licensed by the underlying public data sources. This may be a candidate for private internal research after due diligence, but it is not a verified licence for a publicly deployed/commercial service. See its [dataset catalogue](https://sportsdatavault.com/en/data/) and [terms](https://www.sportsdatavault.com/en/terms).
- **open-matchday (75 competitions)** and **Gamblistics Sport Statistics** have non-commercial restrictions, so they are not cleared for commercial/public deployment. They may only be considered for a genuinely non-commercial use if the complete licence and source conditions are satisfied.

The project still needs a rights-cleared, multi-season source with adequate labelled match statistics for each competition/market. Do not combine competitions under a single league prior or claim that a sparse competition has a validated model.


The event model withholds a competition-feature prediction until it has at least 100 labelled matches for that feature in that competition. This is a minimum availability gate, not a guarantee of calibration quality; the holdout report must still support each market line.


## First five minutes: Goal / No Goal

This is a separate binary target from first-half Over/Under. A match is labelled **Goal** if at least one goal or own goal occurs during the first 300 seconds of the first half; otherwise it is **No Goal**. The public model derives this label only from Football Charts' complete recorded goal-minute lists. A 0-0 match is a verified No Goal only when the source provides complete goal-time coverage; missing or incomplete lists remain unlabelled.

The public collector is:

```bash
python scripts/collect_football_charts.py --output /tmp/football-charts-half-time.csv --report /tmp/football-charts-coverage.json
```

The Football Charts 2026.10 source contains 92 leagues across 42 countries, with completed-season data through 5 July 2026. It contributes observed half-time scores and first-five labels only where complete goal-minute lists are available. Its licence is CC BY 4.0; preserve the attribution in `docs/football-charts-license-manifest.json`. OpenFootball CC0 results and WFD CC BY 4.0 half-time labels add further historical coverage. Wyscout/Pappalardo remains a separate private non-commercial research source under `docs/wyscout-noncommercial-license-manifest.json` and is deliberately excluded from the public runtime model until public/commercial deployment rights are unambiguous.

The model returns `first5_goal_yes` and `first5_goal_no` only when the competition-specific model gate passes. The market engine supports `first_5_minutes_goal` with Yes/No selections, but a calculable research estimate is not automatically live-eligible. Raw and calibrated Brier score, log loss and ECE are checked against the training-rate baseline, with minimum calibration/test sample counts and a 365-day freshness limit.

**Public-source attribution:** Devetak, D. (2026), *Football Match Results and Goal Timing, 92 Leagues (2023-2026), version 2026.10*, Zenodo, https://doi.org/10.5281/zenodo.23348754, CC BY 4.0; OpenFootball, https://github.com/openfootball, CC0-1.0; World Football Database, DOI 10.5281/zenodo.24420784, CC BY 4.0. Raw source files are downloaded at workflow runtime and are not committed.

## Combined public historical-data refresh

The public model workflow merges only sources cleared for public/commercial model use:

1. **World Football Database** — independently observed match results and half-time labels, CC BY 4.0.
2. **Football Charts** — observed half-time scores and first-five goal/no-goal labels from complete goal-minute lists, CC BY 4.0.
3. **OpenFootball JSON and Football.TXT** — observed full-time and explicit half-time scores, CC0-1.0.

Wyscout is kept out of this public training merge because its project-specific manifest is limited to private non-commercial research. open-matchday is downloaded only for source/rights auditing; its corner/card candidates remain quarantined and are not training labels until written upstream permission for automated AI/ML use is established.

The importer canonicalizes country-prefixed competition names across seasons. Cross-source fixture copies are preserved until the merge stage so agreeing observed labels can be combined and disagreements quarantined with row-level provenance. Missing statistics remain blank; they are never changed to zero. Raw datasets stay in the runner's temporary directory and are not committed. The public training manifest is `docs/combined-noncommercial-license-manifest.json`.

Production evaluation uses chronological **prequential** splits within each competition: all fixtures on a date are predicted before same-day results update the rolling state; earlier settled dates may inform later dates, while the final holdout is not used for hyperparameter selection. A separate research-only logistic/Poisson comparison uses a strict frozen 60/20/20 split in which calibration and test labels never update the feature model. Competitions with insufficient distinct dates or labelled samples remain blocked.


## First-five live-market safety gate

A first-five probability is not automatically eligible for live selection just because it can be calculated. The trainer records a per-competition deployment gate and only exposes `first5_goal_yes/no` to the market engine when the untouched test set has at least 50 matches, calibrated Brier score and log loss both beat the training-rate baseline, ECE is at most 0.05, a sufficiently sampled calibrator exists, and the newest labelled data is no more than 365 days old. Otherwise the API returns a research-only estimate with `first5_market_eligible=false`; the betting-market engine receives no probability and fails closed. This prevents old Wyscout history or weak current-season samples from being treated as live-ready predictions.


## Latest collected dataset and holdout result

The combined non-commercial refresh completed successfully with **15,906 match rows**. The merged file contained 2,996 first-five-minute labels, 2,466 matches with both teams' corner totals, 2,466 with both teams' card totals, and 2,636 with half-time goal scores. The raw datasets were kept in the GitHub runner's temporary storage; only the trained model and report were published to the feature branch.

The first-five-minute holdout is not yet live-eligible:
- Wyscout's 2017/18 league matches produced 66–87 out-of-sample matches per competition. France and Spain modestly beat the training-rate baseline on Brier score and log loss, but the latest observations are from May 2018 and fail the 365-day freshness gate. England, Germany and Italy also fail at least one baseline comparison.
- The current open-matchday first-five test sets for top leagues contained only 17–23 matches, below the 50-match minimum; several also failed baseline/ECE checks.
- Therefore **zero competitions currently pass the first-five deployment gate**. The API can return research-only estimates, but it withholds the Yes/No probabilities from the live market engine. This is intentional; no weak or stale estimate should enter a booking slip.

The current event-statistics corpus is useful for building and evaluating the models, but corners/cards/first-half predictions also need larger per-competition holdouts and stronger calibration before being treated as production-ready.
