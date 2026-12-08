# Cash-out evaluation

The SportyBet public fixture adapter does not expose private betslips or
account-specific cash-out offers. This evaluator therefore requires a genuine
current offer copied/exported from the authorised SportyBet interface.

It compares the live offer with estimated hold value:
potential return multiplied by the independently validated joint probability
that all unsettled selections win. A joint model is preferred for correlated
selections. Multiplying per-leg probabilities is allowed only when the input
explicitly asserts and validates independence.

An optional offer_history list tracks the highest cash-out amount previously
observed for the same ticket. This is only a historical record: an old offer
is not assumed to remain available. The current offer must be refreshed and
must be no older than 120 seconds.

Required fields: provider, ticket_id, observed_at, cashout_offer,
potential_return, probabilities_independently_validated, probability_source,
and either joint_remaining_probability or remaining_leg_probabilities plus
remaining_legs_independent=true.

Optional offer_history entries contain observed_at, cashout_offer, and
optionally ticket_id. Run:
python scripts/evaluate_cashout.py --input data/current-cashout-offer.json

The evaluator is read-only. It never accepts a cash-out or places a wager.
It cannot guarantee the future maximum: offers may fall or disappear.
