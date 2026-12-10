# SportyBet live feed and share-code integration

PredictiveWinning has a server-side HTTP adapter for the SportyBet Nigeria public-web fixture feed and the site's non-staking share-code reservation route.

## API status and boundaries

SportyBet does not publish an official third-party developer API. The integration uses undocumented public-web routes described by independent reverse-engineering projects. They are unsupported, may change without notice, and may be rate-limited or blocked. If the service returns 403, 429, malformed data or an incompatible response, the client fails closed. It does not use proxies, stealth browser settings, CAPTCHA workarounds, login credentials or anti-bot evasion.

The currently reported routes are:
- GET /api/ng/factsCenter/pcUpcomingEvents — fixtures and requested markets.
- POST /api/ng/orders/share — creates a shareable betslip code without staking a wager.

The website itself describes a sharing code as a betslip reservation, not a placed bet. The booking POST is single-attempt and never auto-retried because a timeout can leave the result ambiguous.

## Remote feed capture

Run from GitHub Actions or another server with Python 3.10+:

\`\`\`bash
python scripts/sportybet_live_pipeline.py --output data/sportybet-live-snapshot.json
\`\`\`

The feed records exact event, market, specifier and outcome identifiers with current prices and capture time. It excludes H/D/A and double-chance/result markets.

## Share-code preparation

The prediction engine must supply exact SportyBet IDs and independently calibrated probabilities:

\`\`\`json
{
  "selections": [
    {
      "event_id": "sr:match:123",
      "market_id": "18",
      "specifier": "total=2.5",
      "outcome_id": "12",
      "model_probability": 0.41
    }
  ]
}
\`\`\`

Run:

\`\`\`bash
python scripts/sportybet_live_pipeline.py --selections data/model-approved-selections.json --book
\`\`\`

Before requesting a code, the server refreshes the live feed and validates event status, exact market/specifier/outcome, active state, live odds from 2.00 through 4.00 inclusive, independent model probability, positive expected value, no duplicate legs and no result-market selections. Any validation failure prevents the booking request.

A code is accepted only when SportyBet itself returns data.shareCode. The response includes the returned code and share URL, expiry where supplied, and wager_placed=false. No login, stake, wallet, payment or Place Bet operation is implemented.

## Remaining model work

The SportyBet feed supplies fixtures, markets and odds; it does not provide independent xG, corner or card estimates. The existing Poisson model requires those estimates. The pipeline refuses to derive a supposed model probability from bookmaker odds alone. A verified historical results/statistics provider, training data, calibration and walk-forward evaluation are still needed before the application can automatically identify the strongest candidates without a supplied model-probability file.

18+ only. Betting carries financial risk. No prediction or accumulator is guaranteed.


## Deep-odds research shortlist

The live-feed workflow also runs `scripts/build_deep_odds_research.py` and publishes
`data/deep-odds-research.json`. The discovery band is inclusive **2.00–5.00
decimal odds**, across all supported non-result markets present in the captured
snapshot. Each candidate includes the exact event, market, specifier and outcome
IDs, the quoted price, and the other outcomes in that same market so the model
can examine the opposing case.

This report is strictly a research shortlist. It does not infer probabilities
from odds, assign expected value, approve selections, or request a share code.
All model gates remain mandatory. The separate booking validator still enforces
its existing minimum live odds of 2.80, exact live IDs, active outcome, market-
specific out-of-sample evidence, positive expected value and other safeguards.
Result markets remain excluded from the feed/booking pathway. No wager is placed.


### Probability and opposing-outcome diagnostics

The deep-odds report joins independent model estimates only when event ID, market
ID, specifier and outcome ID all match the live market. It reports raw bookmaker
implied probability (1/odds), normalized bookmaker-consensus probability across the
observed active outcomes, market overround, model-versus-market edge, and
model-implied expected value where an exact model estimate exists. Every
opposing outcome is shown with its own price and any exact-match model estimate.

Normalized bookmaker probabilities are a market-consensus benchmark, not an
independent prediction. Model estimates that fail historical validation remain
labelled unvalidated and are diagnostic only. Markets without an exact supported
model retain no independent probability; the report does not fill those gaps
with invented estimates. This enrichment does not change any approval or
booking gate.
