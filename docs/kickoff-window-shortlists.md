# Kickoff-window shortlist script

Create a fresh JSON snapshot from permitted, public fixture/market data and run:

```bash
python scripts/build_kickoff_slips.py --input data/fixtures_snapshot.json
```

The script uses Africa/Lagos local time and creates two windows for today's matches:
- `by_1730`: upcoming fixtures kicking off no later than 17:30.
- `by_1800`: upcoming fixtures kicking off no later than 18:00.

Expected input structure:

```json
{
  "captured_at": "2026-12-06T17:10:00+01:00",
  "source_url": "https://www.sportybet.com/ng/lite",
  "fixtures": [{
    "id": "event-id",
    "home": "Home team",
    "away": "Away team",
    "kickoff": "2026-12-06T17:30:00+01:00",
    "status": "upcoming",
    "markets": [{
      "market": "Double chance",
      "selection": "Home or draw",
      "odds": 1.40,
      "probability": 0.78,
      "source": "SportyBet"
    }]
  }]
}
```

Only include prices captured from SportyBet and probabilities produced by a validated model. The snapshot must be no more than 15 minutes old. The script excludes started, live, finished and stale fixtures, and returns up to two alternative two-leg proposals per window when enough independent fixtures have eligible positive-EV selections. If data is insufficient, it says so instead of inventing picks.

Run tests with `pytest -q`.

**Booking codes:** The output intentionally sets `sportybet_booking_code` to null. SportyBet generates a real booking/share code only after a user adds the actual selections to its own betslip. This tool does not log in, place bets, or generate fake codes. Verify every price and selection in SportyBet before deciding whether to use it.
