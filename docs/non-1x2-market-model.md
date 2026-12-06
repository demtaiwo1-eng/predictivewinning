# Non-1X2 market modelling

PredictiveWinning evaluates available markets beyond Home/Draw/Away. The first probability engine supports:

- Total goals and home/away team goals (Over/Under half-point lines)
- Both teams to score (Yes/No)
- Clean sheet and win to nil (team selection)
- Total-goal odd/even
- Selected exact scores
- First-/second-half goal totals when half-specific expected-goal rates are supplied
- Total/team corners and cards only when separate, independently estimated corner/card rates are supplied

## Important modelling boundaries

Goal markets use an independent Poisson team-goal model. This is a transparent baseline, not a complete football model. Corners and cards are separate event processes: the engine will not infer them from goal xG. It refuses to estimate a market if the necessary rate is missing. Player props, penalties, named-player bookings, and other markets without a dedicated data model are unsupported and excluded.

For each real fixture, rates should be built from time-decayed historical team performance, home/away splits, opponent strength, league scoring environment, lineups/injuries where lawfully available, and current season data. The model must then be calibrated against out-of-sample results. A raw Poisson probability is not a promise or proof that a selection will win.

Compare model probability p with decimal odds o:
- Implied probability (before margin adjustment): 1 / o
- Expected return per unit stake: p * o - 1
- Estimated edge: p - 1/o

Only consider odds at or above 2.80 when that is the requested target, and require positive expected value plus calibrated confidence. Do not manufacture a 2.80 price or lower the probability threshold to fill a ticket. Recheck current SportyBet price, market wording, event status and line before any use.

## Input format

Each market row can include market_type, selection, line, odds, and probability. Alternatively, include fixture-level model_inputs with home_xg and away_xg, plus separate corner/card/half rates if those markets are present; the shortlist builder can derive the model probability for supported market types. Unknown markets are excluded.
