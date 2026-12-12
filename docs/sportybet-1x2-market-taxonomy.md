# SportyBet full-time 1X2 market taxonomy

## Current normalized mapping

The Jackpot 12 capture command requests only market ID `1`. The normalizer accepts it only when the market is active, has no unexpected specifier, and its name is one of the explicit full-time result labels (`1X2`, `Match Result`, or `Full Time Result`). It then requires exactly these outcome IDs and labels:

| SportyBet outcome ID | Normalized outcome | Accepted labels |
|---|---|---|
| `1` | home | `1`, `Home`, `1 Home`, `Home Win` |
| `2` | draw | `X`, `Draw`, `X Draw`, `Draw X` |
| `3` | away | `2`, `Away`, `2 Away`, `Away Win` |

This mapping is cross-checked against two independent public reference implementations:
- [SportyBet MCP reference](https://github.com/UbongErnest/Sportybet-mcp)
- [SportyBet odds-data reference](https://github.com/patrickopodev/Bet-Odds_data)

These are third-party references, not official SportyBet API documentation. SportyBet's web feed is undocumented and unsupported. Therefore the normalizer also checks the raw market name, market ID, active status, specifier and all three outcome IDs/labels. A mismatch is rejected; the mapping is not inferred from odds.

## Capture safety

`scripts/capture_jackpot_1x2_snapshot.py` is deliberately double-locked. It requires both the `--provider-cooldown-cleared` CLI flag and `SPORTYBET_BIZCODE_19411_CLEARED=1`. It must not be invoked while the provider restriction or cooldown remains unresolved. It requests market ID `1` only, never creates a share code and never places a wager.

A captured market is still not approved. It must be reconciled to a discovered ESPN fixture by exact teams, competition and kickoff; its exact provider event/market/outcome IDs must match; its price must be 2.00–4.00 and no older than 15 minutes; the independent model must pass its competition-specific holdout gates; and the selected outcome must be the model's modal outcome with positive expected value.
