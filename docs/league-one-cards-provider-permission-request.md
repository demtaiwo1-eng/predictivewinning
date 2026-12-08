# League One cards data permission request

Please confirm in writing that you own or are authorised to license the underlying match-card statistics and grant the following rights:

1. Coverage includes **EFL League One**, with match dates, home/away teams, home cards and away cards.
2. The exact card definition is documented, including yellow cards, direct reds and second-yellow dismissals.
3. We may download, retain and process these records for machine-learning training and chronological validation.
4. We may retain and use derived model parameters and statistical outputs for the intended private, public or commercial deployment scope.
5. Attribution, retention, redistribution, audit and deletion requirements are specified.
6. Access to the exact required competition and market scope costs **US$0**.
7. No subscription, payment card, paid trial, or paid upgrade is required for that scope or its ongoing refresh.
8. The applicable licence or signed permission document, effective date and authorised licensor are identified.

## Required CSV contract

`date,competition,home_team,away_team,home_cards,away_cards,cards_source_id,cards_source_url,cards_definition`

The source ID and URL must identify the actual source of the card values, not just the fixture-results provider. `cards_definition` must be `yellow_plus_red` and match the provider's written definition. Missing labels remain missing; never impute zero or estimates.

After permission is verified, register the source in `docs/league-one-cards-source-registry.json` with exact competition and market coverage, licence and evidence URL. Then run the source audit and chronological trainer. A passing source audit is not model approval.

The unchanged model gates are at least 50 untouched chronological test matches, at least 30 calibration matches, Brier and log loss both better than the training-rate baseline, ECE no greater than 0.05, and newest eligible label no older than 365 days.

**No permission is assumed.** Do not mark any registry permission true until actual provider terms or signed authorisation have been reviewed and cover the required use. A paid plan is not acceptable for this project, even if a free trial or partial free tier exists.
