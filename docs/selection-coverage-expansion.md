# Expanding genuine selection coverage without weakening approval gates

## Objective

Increase the number of worldwide fixtures that can become eligible by expanding rights-cleared historical coverage, competition mapping, market labels, and validated model cohorts. Do not lower any approval threshold or manufacture a pass.

## Non-negotiable selection gates

A candidate remains blocked unless all applicable checks pass:

- Exact SportyBet fixture identity and event ID.
- Exact market ID, line/specifier, and outcome ID.
- Current SportyBet price in the inclusive 2.00–4.00 range, captured no more than 15 minutes before evaluation.
- Independent probability for the exact market, from a rights-cleared model trained without bookmaker odds.
- Chronological calibration and untouched holdout evidence for that competition/market cohort.
- Positive expected value at the exact price. For ordinary binary markets: EV per unit stake = p × odds − 1. For Asian lines with a push: EV = p_win × (odds − 1) − p_loss.
- Existing sample, freshness, Brier/log-loss baseline, and ECE requirements.
- No share-code operation while the SportyBet provider restriction is unresolved.

## Workstreams that increase real coverage

### 1. Broaden rights-cleared historical results
Build a source registry and ingestion connectors for more countries and divisions, including African, Asian, South American, North American, women's, and lower-division football. Preserve source URL, licence evidence, access date, checksum, row provenance, country, competition, team IDs, and observed result labels. Never infer missing results or stats. Exclude any provider whose terms do not explicitly permit the intended model training and deployment.

### 2. Increase competition mapping
Maintain country-scoped, tier-scoped competition IDs and reviewed aliases. Add new aliases only after reconciling the live SportyBet competition to the historical competition. Ambiguous names must remain blocked. Do not merge two leagues just to inflate sample size.

### 3. Expand exact market label coverage
Prioritise full-time goals, BTTS, first-half goals, corners, and cards only where the source supplies independently observed labels and a compatible market definition. Keep separate models and gates per market/line/definition. Do not derive corners or cards from goals, and do not impute missing labels.

### 4. Use a validated hierarchy, not a gate bypass
Where team history is sparse, research a hierarchical model with competition-level priors and team-level shrinkage. A candidate can be promoted only if the hierarchical model itself passes chronological calibration and untouched holdout tests for the cohort it serves. If it does not beat the current baseline, it remains research-only. Never use an unvalidated global model as a substitute for a missing league model.

### 5. Increase discovery volume
Scan the complete eligible worldwide fixture feed, not a hand-picked shortlist. Discover every available supported market per fixture, then rank by independently estimated EV after the price/freshness checks. Keep a large research queue and a smaller approved queue. The app must report the number blocked at each gate and the reason.

### 6. Add explicit coverage and acquisition dashboard
Show:
- competitions and teams with rights-cleared historical data;
- labelled sample count and latest label date by competition/market;
- calibration and holdout sample sizes;
- Brier score, log loss, baseline comparison, and ECE;
- source rights status and provenance completeness;
- live fixtures/markets discovered, price-qualified, model-qualified, EV-qualified, and finally approved;
- the top missing-data actions that would unlock more coverage.

## Jackpot 12 handling

The Jackpot 12 is a distinct 1X2 task. Do not reuse goal-market probabilities or bookmaker-implied probabilities as an independent model. Build a dedicated calibrated home/draw/away model, test it chronologically, and require all 12 exact fixtures to reconcile. Display the best-probability outcome and all three probabilities, but do not label the line approved unless each match and the overall model gates pass. A partially qualified jackpot should be labelled incomplete, not silently filled.

## Release and evidence rules

- Keep development on `feat/jackpot-12-independent-model`; do not push to the Render auto-deploy branch.
- Keep production unchanged until auto-deploy is verified off and user approves a release.
- Do not claim more selections pass until a fresh run emits the exact fixture/market IDs, capture timestamp, model artifact version, validation report, probability, price, EV, and gate-by-gate decision.
- No fabricated odds, probabilities, data rights, event IDs, share codes, or successful tests.
