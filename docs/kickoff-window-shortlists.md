# Non-1X2 kickoff shortlist

The shortlist builder now ignores 1X2 and double-chance/result markets. Each proposed selection must have a SportyBet decimal price of at least 2.80 and positive model expected value.

The builder does not accept hand-entered probability as a substitute for a model. Each fixture needs model_inputs, and each market needs a supported market_type, selection, line (where applicable), and current odds.

Example input:

\`\`\`json
{
  "captured_at": "2026-12-06T17:10:00+01:00",
  "source_url": "https://www.sportybet.com/ng/lite",
  "fixtures": [{
    "id": "event-id",
    "home": "Home team",
    "away": "Away team",
    "kickoff": "2026-12-06T17:30:00+01:00",
    "status": "upcoming",
    "model_inputs": {
      "home_xg": 1.55,
      "away_xg": 1.05,
      "home_corners_rate": 5.2,
      "away_corners_rate": 4.1,
      "home_cards_rate": 1.8,
      "away_cards_rate": 2.2
    },
    "markets": [{
      "market_type": "total_goals",
      "selection": "Over",
      "line": 2.5,
      "odds": 2.90,
      "source": "SportyBet"
    }]
  }]
}
\`\`\`

Supported probability models are documented in [non-1x2-market-model.md](non-1x2-market-model.md). Goal markets use goal-rate inputs. Corners and cards require separate independently estimated rates; xG is never reused as a corner/card rate. Unsupported market types are excluded.

The script uses Africa/Lagos time, rejects stale snapshots older than 15 minutes, excludes started/live/finished fixtures, and creates up to two alternative two-leg proposals in each configured kickoff window. Each leg must independently meet the 2.80 floor. The model expected value calculation is p × odds − 1, where p is the estimated selection probability.

Run tests with \`pytest -q\`.

Booking codes are never fabricated. A proposal is not a bet or a SportyBet booking code. The user must verify the exact market and price in SportyBet and use SportyBet's own share/booking-code feature if available.
