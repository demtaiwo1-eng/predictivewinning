# Cash-out evaluation

The SportyBet public fixture adapter cannot see a user's private betslip,
account-specific cash-out offer, or cash-out availability. The provider does
not publish a supported third-party API for these private account actions.
The project must not invent a cash-out endpoint or infer an offer from public
match odds.

The read-only evaluator accepts a fresh genuine offer exported or entered from
the authorised SportyBet interface. It compares the offer with a theoretical
hold value: potential return multiplied by the product of independently
estimated probabilities for every remaining leg.

The evaluator requires a timestamp no older than 120 seconds, provider and
ticket identification, independently validated probabilities, and a source
reference. It reports whether the observed offer is above or below estimated
hold value. It does not accept or execute a cash-out.

Example input JSON fields:
- provider: SportyBet
- ticket_id: your ticket reference
- observed_at: current ISO-8601 timestamp with timezone
- cashout_offer: actual displayed offer
- potential_return: displayed maximum return
- remaining_leg_probabilities: independent probabilities, one per unsettled leg
- probabilities_independently_validated: true only when validation exists
- probability_source: report or model reference

Run: python scripts/evaluate_cashout.py --input data/current-cashout-offer.json

The probability product assumes remaining legs are independent. Correlated
legs require a validated joint probability model. The highest offer observed
so far is not necessarily the highest offer SportyBet will ever make. Offers
may fall or disappear while waiting. No strategy can guarantee the future
maximum. Final acceptance remains manual in SportyBet.
