# SportyBet public Code Hub observations

The collector opens SportyBet's public Code Hub at
https://www.sportybet.com/ng/m/code-hub/codes?category=featured using ordinary headless
Chrome and reads the visible "Recommended Football Codes" cards.

## What is captured

- Public booking/share code shown on each card
- Displayed fold count and combined odds
- Provider-displayed "Correct x of y" summary, when present
- Visible selection-price text snippets for audit
- Timestamp, source URL, and content fingerprint

The workflow runs every six hours and appends only changed card states to
data/sportybet-code-hub-history.jsonl. This creates a dated observation history
from the point collection is enabled; it cannot recover older Code Hub states
that were never archived.

## What this data does not prove

A public shared code is a betslip that another user can load. It is not proof
that the creator staked money or that the slip was placed. The collector marks
stake status as unknown and never treats the displayed combined odds as a
probability.

A displayed "Correct x of y" value is retained as a provider-reported aggregate
only. It does not reveal which individual legs were correct, cannot be used as
individual match labels, and may be selection-biased because the Code Hub shows
recommended/shared slips rather than a random sample of all bets.

The data is suitable for a community-selection benchmark and public-market
sentiment research. It must not replace independent match results, market
statistics, chronological holdouts, or competition/market-specific calibration.
No model gate or approval threshold is changed.

## Safety and scope

- Public page only; no sign-in or account history access
- No loading of individual codes or automated betting actions
- No stake entry, wager placement, share-code creation, or cash-out
- No stealth, proxy rotation, CAPTCHA bypass, or fingerprint evasion
- If the page structure changes or is blocked, the collector fails closed


## Current capture limitation

The initial public-page observation was imported after a rendered public scrape
returned ten visible code cards and their fold counts. The page also displayed
a data-loading warning, so odds, selections, and settled outcomes were not
reliably available. Profile handles and follower counts were discarded.

The GitHub-hosted Chromium runner currently renders the Code Hub shell but
receives zero card records from the feed. The scheduled job has therefore been
disabled rather than creating empty or misleading training data. The workflow
is manual-only until the public card feed can be read reliably from that
environment.

To import a saved public page text export without browser automation:

```bash
python scripts/sportybet_code_hub.py \
  --input-text /path/to/code-hub-page.txt \
  --source-url https://www.sportybet.com/ng/m/code-hub/codes?category=featured \
  --output data/sportybet-code-hub.json \
  --history data/sportybet-code-hub-history.jsonl
```

This importer preserves only visible card metadata. It does not infer missing
odds, selections, placed-bet status, or outcomes.
