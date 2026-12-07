# Keyless odds research workflow

This workflow has no API key, subscription secret, provider login, or automated sportsbook scraping.

## 1. Prepare a CSV

Copy `docs/manual-odds-template.csv` to `data/manual-odds.csv` and populate it with prices and exact identifiers from a source you are entitled to access and use. The five accepted competition keys are:

- `ITA_2_serie-b`
- `AUT_1_bundesliga`
- `ENG_5_national-league`
- `NED_1_eredivisie`
- `SCO_1_premiership`

Required columns are:

`event_id,kickoff,home,away,competition,country,market_id,specifier,outcome_id,market_type,selection,line,odds,odds_last_update`

All timestamps must include an explicit timezone offset. Odds must be decimal prices. Include both Over and Under outcomes when available so the report can compare opposing outcomes. Do not invent event, market, specifier or outcome identifiers.

## 2. Run locally

```bash
python scripts/import_manual_odds.py --csv data/manual-odds.csv --output data/manual-odds-snapshot.json
python scripts/run_keyless_research.py --input data/manual-odds-snapshot.json --output data/keyless-qualified-research.json
```

The pipeline applies the existing independent-model market gates, 2.80–5.00 decimal odds band, four-hour quote freshness check and positive expected-value test. It reports opposing outcomes separately.

## 3. GitHub Actions

Commit `data/manual-odds.csv` to `feat/prediction-research-engine`, or manually dispatch **Keyless manual odds research**. The workflow requires no repository secrets.

## Important limitations

- This removes API-key dependencies; it does not cancel a data source's licence, copyright, terms or usage limits. Use only prices you are allowed to use.
- No unauthenticated scraping or private endpoint workarounds are included.
- Manually imported identifiers are not assumed to be SportyBet identifiers. The importer always marks them non-bookable.
- The script cannot create a genuine SportyBet share code or place a wager. SportyBet previously rejected the public endpoint with upstream code `19411`; this change does not bypass that rejection.
- Without a permitted current odds feed or a fresh user-supplied CSV, the correct output is zero eligible selections, not fabricated odds.
