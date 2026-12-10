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

## Durable prediction history (Supabase)

The dedicated Supabase project is `predictivewinning` (EU West 1). Its private `public.pw_prediction_audit` table stores append-only prediction payloads. Row Level Security is enabled; direct `anon` and `authenticated` access is revoked. The Flask server uses the service-role key only on the backend.

Set these environment variables on the web-service host (never in browser JavaScript, committed files, or public GitHub variables):

- `SUPABASE_URL=https://embivmepydxksnhebayt.supabase.co`
- `SUPABASE_SERVICE_ROLE_KEY=<server-side Supabase service-role secret>`

When both are present, `POST /api/analyse` writes to Supabase and `GET /api/history` reads the latest 500 records. If Supabase is configured but unavailable, the API fails visibly instead of silently pretending the record was saved. Without these variables, local development uses the JSONL file fallback; that fallback is not durable on ephemeral hosts. `GET /api/status` reports the active audit-storage mode.

## Historical SportyBet odds-to-result research ledger

The scheduled live-feed job can append a complete timestamped SportyBet market snapshot to the existing private `pw_prediction_audit` Supabase table. The archive stores the raw fixture/market/outcome payload, capture timestamp, exact provider IDs, all active prices (not only the 1.50–6.00 discovery band), a SHA-256 snapshot fingerprint and coverage counts. Records are append-only and marked `training_eligible: false` until an independently sourced, correctly defined settlement label is joined and audited.

Configure the GitHub Actions repository secrets `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` to enable scheduled archival. The live scan still runs if these secrets are absent, but its output explicitly reports `odds_ledger.status=not_persisted`; do not treat the 3-day Actions artifact as a durable history. The dashboard's Historical odds archive panel reports only the latest 100 archived snapshots.

`GET /api/odds-history` exposes snapshot metadata, not raw private odds payloads. Historical outcomes are not yet settled by this change: result labels must come from a rights-cleared independent source, match exact event/market/specifier/outcome identity, and be checked against market settlement rules before model training. No bookmaker-implied probability is treated as independent evidence. No odds snapshot alone can approve a selection or create a share code.

The dashboard tracks at most 12 actual candidate rows and shows their current model/live-price gate state. It never fills missing slots. The 2.00–4.00 inclusive selection odds, positive-EV, independent validation, freshness, exact-market and maximum-12 approval requirements are unchanged.

## Expert selection-readiness audit

Before retraining or changing any selection settings, run the read-only readiness audit:

```bash
python scripts/selection_readiness_audit.py
```

It checks historical labelled-match coverage by competition and event type, freshness, the latest model's market-specific holdout/calibration gates, and the live scanner's research/price blockers. It writes `data/selection-readiness-audit.json` with prioritised next actions. You can override paths with `--input`, `--model-report`, `--live-scan`, `--license-manifest`, and `--output`.

The audit does not invent data, retrain without a licence manifest, relax thresholds, or request a booking code. After reviewing its report and supplying a rights-cleared dataset, train with `scripts/train_independent_event_model.py`, rerun the audit, and then run the live scanner. A share-code request remains a separate, single-attempt operation and requires a non-empty approved-selection file.

## Market-specific data expansion and model experiments

Before adding more fixtures to the live selection list, profile the licensed historical labels by competition and market:

```bash
python scripts/market_data_gap_report.py --input data/licensed-event-results.csv --license-manifest docs/combined-noncommercial-license-manifest.json
```

This writes `data/market-data-gap-report.json`, showing observed corner, card, first-half and first-five label counts, freshness, duplicate fixture rows, and the additional-label gap per competition. The 250-label planning target is an estimate for building a 50-match final test slice under a 60/20/20 split; it is not an approval shortcut or guarantee.

For controlled model research, run:

```bash
python scripts/optimise_market_model.py --input data/licensed-event-results.csv --license-manifest docs/combined-noncommercial-license-manifest.json
```

The experiment compares recency-decay and shrinkage settings on an early chronological validation window, then trains and evaluates the selected configuration using the later calibration and final-test periods. If the validation window lacks at least three market/competition cohorts and 100 predictions, it retains the existing defaults. Outputs are separate `*-tuned` model/report files plus `data/market-model-experiment.json`; they do not replace the live model automatically. Review every final market gate before any promotion.

Both scripts require an explicit licence manifest. The repository's combined manifest currently permits private non-commercial research only; do not use its data or derived models for commercial deployment without new verified permissions. Neither script changes approval thresholds, creates synthetic labels, approves fixtures, or requests a SportyBet share code.


## England League One cards: source and holdout acquisition gate

The near-pass market is **ENG_3_league-one / Cards Over 4.5**. Its latest report has 40 out-of-sample matches, 37 calibration matches and ECE 0.02784; the unchanged approval requirements are 50 test matches, 30 calibration matches, Brier and log loss better than baseline, ECE <= 0.05, and market-label freshness <= 365 days.

Do not add rows from a compilation merely because it contains card columns. Each card observation must carry its own source ID, source URL and exact label definition, and the source registry must grant ML training permission for this competition and market.

Current source findings:
- `open-matchday` includes EFL League One card columns, but its disclaimer says upstream provider terms remain applicable. Its Football-Data provider explicitly excludes AI data-training projects. These rows are blocked from card-model training unless the rights holder provides separate written permission.
- Football-Data.co.uk has League One match statistics, including bookings and red cards, but its current published policy excludes AI data-training projects. Do not use it to train or validate this model.
- The Pappalardo/Massucco Wyscout dataset is CC BY 4.0, but its documented English coverage is the top division, not EFL League One.
- The CC BY 4.0 English Football League results dataset has historical results and dates, not card labels. It can help verify fixture identities, not supply card totals.

A pinned 2026-12-06 open-matchday snapshot contained 203 rows with card totals for ENG_3_league-one, dated 2026-08-15 through 2026-12-01. This is a coverage inventory only: the CSV's `source` field identifies the winning result-row source, not necessarily the source of the card statistics, and the compilation does not establish per-card ML-training rights. These 203 observations are therefore **not eligible model records**. The source audit workflow refreshes this inventory weekly but uploads only summary metadata, never raw rows.

Fetch and inspect the pinned candidate snapshot:

```bash
python scripts/collect_league_one_cards_candidates.py \
  --output /tmp/league-one-cards-candidate.csv \
  --metadata /tmp/league-one-cards-candidate-metadata.json
```

Audit a candidate source file before any model ingestion:

```bash
python scripts/audit_league_one_cards_sources.py \
  --input data/league-one-cards-candidate.csv \
  --registry docs/league-one-cards-source-registry.json
```

The candidate CSV must include `date,competition,home_team,away_team,home_cards,away_cards,cards_source_id,cards_source_url,cards_definition`. Only `yellow_plus_red` is accepted by the current schema. The script rejects unknown or out-of-scope sources, missing labels, bad/future dates and duplicate fixtures. It writes a source audit and an eligible-only CSV; its output is not an approval.

**Current acquisition status: no independently licensed source has yet been verified for EFL League One aggregate card labels with ML-training permission.** The source registry deliberately admits zero of the known candidate sources. Do not lower gates or treat the near-pass as approved. The next valid route is a source with an explicit compatible licence or written permission covering this exact competition, card definition, ML training and derived model use.

## Live service diagnostics and market scanning

Run a read-only check of the deployed service:

```bash
python scripts/diagnose_service.py
```

Refresh SportyBet's public upcoming non-result markets and compare supported corners, cards and first-half lines with the competition/team event model:

```bash
python scripts/scan_non_result_markets.py
```

The scanner writes a research report to `data/non-result-market-scan.json` and exact IDs for only model-gate-approved selections to `data/model-approved-selections.json`. A candidate is not approved unless its market-specific chronological holdout has at least 50 test matches, at least 30 calibration matches, beats the training-rate baseline on both Brier score and log loss, has ECE no greater than 0.05, and uses data no older than 365 days. Unapproved estimates are kept in the research report and cannot enter the booking script.

Request one non-staking share code only when the approved selection file is non-empty:

```bash
python scripts/request_share_code.py
```

The share-code script refreshes live SportyBet markets, rechecks exact event/market/specifier/outcome IDs and odds, and makes at most one share request. It does not place a wager. A code is shown only when SportyBet actually returns a valid `shareCode`.

## Server-side SportyBet live integration

A server-side HTTP adapter reads SportyBet Nigeria's public-web fixtures, non-result markets and odds, then can request a genuine share/booking code for exact model-approved selections. It does not need the user's browser, phone, or local Chrome.

Capture a live fixture/market snapshot:

```bash
python scripts/sportybet_live_pipeline.py --output data/sportybet-live-snapshot.json
```

Prepare a JSON file containing exact SportyBet event/market/specifier/outcome IDs and independent model probabilities, then request a share code:

```bash
python scripts/sportybet_live_pipeline.py --selections data/model-approved-selections.json --book
```

The pipeline re-fetches current fixtures and validates each event is upcoming, the exact market and outcome are still active, the current price is between 2.00 and 4.00 inclusive, the model probability is valid, expected value is positive, and the selection is not H/D/A or a duplicate. It stops without booking if any check fails. The only write operation is SportyBet's non-staking share-code reservation route; no login, stake, wallet, payment, or Place Bet operation exists. Booking POST is single-attempt and never auto-retried.

The GitHub Actions workflow `.github/workflows/sportybet-live-pipeline.yml` captures the public feed remotely every 30 minutes and on manual dispatch. The artifact is retained for 3 days.

**Important API limitation:** SportyBet does not publish an official third-party developer API. This adapter uses undocumented public-web endpoints reported by independent projects. They are unsupported and may change or be blocked. It uses ordinary HTTP, modest request pacing, and no stealth, proxies, CAPTCHA workarounds, or access-control bypass. If the upstream rejects access, the workflow reports an error and stops.

## Prediction-model limitation

The feed provides fixture, market and odds data. It does not provide independent xG/corners/cards estimates or a calibrated probability model. The existing Poisson engine still requires independent model inputs; this integration deliberately refuses to invent probabilities from SportyBet's own odds. Historic data, calibration and walk-forward backtesting remain necessary before fully automatic candidate generation is trustworthy.

Accumulator multiplication is only an independence baseline and can be wrong when legs are correlated. No system guarantees a winning prediction or booking code.

18+ only. Research and education; betting involves financial risk. Never stake money you cannot afford to lose.

## Historical team model and calibration

The repository includes a chronological historical team-strength model using home/away scoring and conceding history, recency weighting, opponent-adjusted Elo, Poisson goal probabilities and sigmoid calibration. It evaluates Over 1.5/2.5/3.5 and BTTS Yes. It does not pretend to model corners, cards or first-half markets without their own labelled datasets.

Prepare a licensed CSV with `date,home_team,away_team,home_goals,away_goals`, then run:

```bash
python scripts/train_historical_model.py --input data/historical-results.csv --license-manifest data/data-license-manifest.json
```

This writes a backtest report and a reusable `data/historical-team-model.json` artifact. The Flask endpoint `POST /api/historical-model/predict` accepts `{"home_team":"Team A","away_team":"Team B"}` and uses that artifact (override its path with `HISTORICAL_MODEL_PATH`). Backtests use chronological 60/20/20 splits; matches on the same date are predicted as a batch before that date's results update ratings, preventing same-day leakage. The final 20% is held out from calibration fitting.

## Chronological validation policy

The production event-rate model uses a prequential chronological 60/20/20 evaluation: all fixtures on a date are predicted before that date's results update the rolling state, and previously settled holdout dates may inform later dates. The final holdout is not used to select hyperparameters. A separate research-only logistic experiment uses a strict frozen 60/20/20 split: only training labels update the feature model, calibration labels fit the calibrator, and calibration/test labels never update model features. That candidate is not promoted automatically and cannot change approval gates.

## Generated research artifacts

The inference model committed at `data/independent-event-model.json.gz.b64` uses compact decayed sufficient statistics rather than retaining every historical event in the runtime artifact. Full chronological model reports, source-row provenance, tuning experiments, data-gap reports and quarantines are uploaded as GitHub Actions artifacts with retention limits; they are not committed as application source. The readiness audit reads the compact model's market gates when the detailed report is absent. The artifact round-trip tests require identical predictions before and after compaction.

## Independent event models: corners, cards and first-half goals

A separate competition-scoped model estimates corner rates, card rates and first-half goal rates from their own historical labels. It does not infer corners/cards from full-time xG. Training uses chronological 60/20/20 partitions, same-date batch predictions to prevent leakage, market-specific sigmoid calibration, and untouched final-test Brier/log-loss/ECE reports by competition.

Prepare a CSV containing `date,competition,home_team,away_team` plus the available pairs `home_corners,away_corners`, `home_cards,away_cards`, and `half_time_home_goals,half_time_away_goals`. Then run:

```bash
python scripts/train_independent_event_model.py --input data/licensed-event-results.csv --license-manifest data/data-license-manifest.json
```

This creates `data/independent-event-model.json.gz.b64` and `data/independent-event-report.json`. The API endpoint `POST /api/independent-event-model/predict` accepts `competition`, `home_team` and `away_team`; its `model_inputs` can be passed to the market probability engine. Unknown or missing rates fail closed.

**Data gate:** no sufficiently large dataset has yet been verified as licensed for this product's intended deployment across all SportyBet competitions. Public datasets with CC-BY-NC or non-commercial restrictions must not be used for commercial training. See `docs/independent-event-model.md` for current licence findings and the required data contract. No real-world event-model backtest is claimed until a permitted dataset is imported and trained.

Choose `use_scope` as `private_noncommercial` or `commercial_public` in the licence manifest. A private non-commercial workflow requires explicit non-commercial, ML-training and derived-model deployment permission; a commercial/public workflow additionally requires explicit commercial permission. This prevents assuming the project's intended use.

## First five minutes: Goal / No Goal

A separate binary model estimates whether at least one goal (including an own goal) occurs in the first 300 seconds of the first half. Public model training derives this label only from complete goal-minute lists in the Football Charts CC BY 4.0 dataset; it does not infer labels from full-time or half-time scores. OpenFootball CC0 results and World Football Database CC BY 4.0 labels supplement the public historical corpus. Wyscout/Pappalardo remains a separate private non-commercial research source and is deliberately excluded from the public runtime model.

- Public collector: `scripts/collect_football_charts.py`
- Workflow: `.github/workflows/first-five-minute-model.yml`
- Public attribution: `docs/football-charts-license-manifest.json`
- Private Wyscout research manifest: `docs/wyscout-noncommercial-license-manifest.json`
- Market: `first_5_minutes_goal`, selections `Yes` / `No`

Football Charts covers 92 leagues across 42 countries, with completed-season labels through 5 July 2026. That is broad source coverage, not proof that every SportyBet competition has enough independent samples. The model withholds a live probability unless the competition passes the market-specific sample, baseline, calibration and freshness gates. It does not guarantee a goal or no goal.

### Public model-data scope and validation

The public model refresh merges only World Football Database CC BY 4.0, Football Charts CC BY 4.0 and OpenFootball CC0-1.0. Open-matchday is downloaded only for rights auditing; unverified corner/card candidates are quarantined. Wyscout data is not included in the public model artifact because its project-specific manifest limits use to private non-commercial research. Raw source files are not committed.

The production evaluation is chronological and prequential: same-date fixtures are predicted before same-day outcomes update the rolling state, and the final holdout is not used for hyperparameter selection. A separate strict frozen logistic/Poisson experiment keeps calibration and final-test labels out of feature updates. The latest successful historical-refresh artifact is the source of truth for current counts and per-competition metrics.

**Live selection status:** the most recent completed SportyBet readiness audit found zero independently approved and zero live-eligible selections. No share code is issued unless both the independent model and exact live market/price gates pass.

## Production web deployment

The Flask app is WSGI-ready. On Render, create a Web Service connected to this repository and branch, set the build command to `pip install -r requirements.txt`, and the start command to `gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60 app:app`. The included `Procfile` provides the same start command on platforms that read it. Verify `/health` and `/api/status` after deployment.

The historical and event-model artifacts are refreshed through GitHub Actions and stored on the feature branch. First-five predictions remain research-only because no competition currently meets the live calibration and freshness gate.

**Persistence status:** the prediction audit trail now has a dedicated Supabase table and backend-only REST integration. Production durability becomes active only after the web-service environment is given both Supabase variables above. Never put the service-role key in the frontend or repository.

## SportyBet team-information panel (context-only capture)

The public Nigeria match-details page exposes a Sportradar-branded team-information widget. A live browser inspection confirmed these visible sections and fields:

- Head-to-head summary, previous-meeting counts, win-probability percentages and scored/conceded averages
- Recent form cards for both teams with W/D/L, opponent and score
- Each recent-form card exposes a provider match identifier in its \`data-sr-match-id\` attribute
- League-position/form summaries, usual lineup, recent-match lineup samples, managers, venue and top scorers where supplied by the page

The recent-form cards do **not** expose match dates. Their provider IDs are captured as provenance, but they are not yet independently resolved to dated historical events with verified team identities and final results. Team-information coverage is fixture-dependent: some public match pages expose only the event header and markets, and the collector records those pages separately rather than reporting a missing panel as a successful team-information capture. Therefore all form cards and aggregate summaries remain context-only, are marked ineligible as training labels and model inputs, and cannot change model probabilities or pass a selection gate. The result letters and displayed scores are retained as page context only; they are not silently promoted to independent labels.

The read-only collector opens each exact live-feed match route, verifies the \`sr:match\` ID and both team names against the fixture, and records capture time, source URL, visible provider match IDs, head-to-head text, lineup text and form/league-position context. It prioritizes up to eight fixtures with the most active outcomes priced in the 1.50–6.00 discovery band. It uses ordinary headless Chrome and does not sign in, select odds, submit a betslip, request a share code, or place a wager. The optional context job cannot block or alter the core live-market selection pipeline.

Run the collector manually against an existing snapshot:

\`\`\`bash
python scripts/collect_sportybet_team_info.py \\
  --snapshot data/sportybet-live-snapshot.json \\
  --output data/sportybet-team-info.json \\
  --max-fixtures 8
\`\`\`

Before any recent-form card can become a historical model row, the project must resolve its provider match ID to a dated historical event and independently verify competition, home team, away team, final score/result, and the source's permission for model training. The target fixture's feature snapshot must also be captured before kickoff. No date may be inferred from card order, and no provider ID alone is sufficient to establish an eligible label.

## Variable odds availability by fixture

SportyBet does not publish a fixed number of markets or priced outcomes for every fixture. The collector and research report therefore treat market/outcome counts as variable per event. They do not pad missing markets, infer unavailable prices, or reject a fixture merely because it has fewer markets than another.

The deep-odds artifact now reports, for every fixture, the number of markets returned, active outcomes, active outcomes with valid prices, and outcomes within the configured 1.50–6.00 discovery band. It also reports per-market coverage and aggregate totals, distinguishing fixtures with no markets from markets with no active outcomes or partially missing prices. Market-normalized probabilities are calculated only when all observed active outcomes have valid prices; otherwise the report explicitly marks normalization unavailable.

Research selection limits (including the maximum of 12 eventual share-code legs) are separate from feed coverage. A fixture can contribute any number of eligible candidate markets; final selection remains subject to the independent validation, exact live identity/price, freshness and positive-EV gates. The report does not fill a target count.

## Open-source dataset ingestion and rights registry

The CC0 importer is scripts/import_openfootball_cc0.py. It normalizes OpenFootball football.json and Football.TXT snapshots from 11 pinned repositories (football.json, World, England, Europe, España, Italy, South America, Internationals, Champions League, Euro and Austria) into a provenance-bearing CSV, preserving a source ID and URL per row. The scheduled/manual workflow .github/workflows/openfootball-cc0-refresh.yml downloads pinned snapshots from OpenFootball football.json, World, England, Europe, España, Italy, South America, Internationals, Champions League, Euro and Austria repositories. It records each source commit and archive checksum, audits competition/market coverage, and keeps raw data and reports in a short-retention Actions artifact, not in Git. It runs importer and independent-model tests without changing any approval constants.

```bash
python scripts/import_openfootball_cc0.py --input-dir /path/to/football.json --output /tmp/openfootball.csv --coverage /tmp/openfootball-coverage.json
```

See docs/open-source-football-data-registry.json for the multi-sport discovery ledger and docs/openfootball-cc0-license-manifest.json for the CC0 use declaration. The importer accepts only observed full-time results and explicitly present half-time scores. Missing corners, cards and first-five event labels stay blank; no labels are inferred. Future-dated fixtures are quarantined from the historical training CSV using the UTC run date, with counts and examples recorded in the provenance-stamp report. World, England, Europe, España, Italy, South America, Internationals, Champions League, Euro and Austria are included in the automated source snapshot. Each source is independently pinned and checked against the goal-results CC0 registry before its rows can enter the goal-results training CSV. Nigeria's Premier Football League is listed in OpenFootball World coverage.

Other sport sources are catalogued separately: Cricsheet (cricket, CC BY-SA), nflverse (American football, attribution review), OpenPowerlifting (CC0), and tennis/baseball research sources with their own restrictions. They must use separate sport-specific schemas, models and validation. Non-commercial or unclear sources are quarantined from commercial/public training. Public access alone is never treated as a licence.

**Current implementation boundary:** OpenFootball JSON is the only new source adapter implemented in this change. The Football.TXT adapter and non-football sport adapters remain follow-up work. This is not yet an all-sports live feed and does not provide SportyBet odds. Run the existing independent-event-model validation unchanged; a historical result dataset cannot validate corners/cards or another sport's markets without observed labels and its own holdout evidence.
