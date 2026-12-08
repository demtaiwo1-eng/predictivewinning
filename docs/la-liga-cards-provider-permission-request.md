# La Liga card-statistics source and permission request

**Subject:** Request for field-level source attribution and private non-commercial ML research permission for La Liga card counts

Hello,

We are auditing a small, private, non-commercial football research project and would like to verify the rights and provenance of the La Liga match-level yellow/red card fields published in the open-matchday dataset.

The 2026/27 La Liga results file currently exposes 151 complete candidate card rows. All 151 rows carry the row-level `source` value `fixturedl`, but the dataset documentation describes that field as the winning provider for the whole match row. We cannot safely infer that it identifies the provider of each card field.

Could you please confirm:

1. Which upstream provider supplied `home_yellow`, `away_yellow`, `home_red` and `away_red` for La Liga 2026/27?
2. Whether each card field has the same source as the row-level `source` field, or whether field-level provenance is available separately.
3. Whether the counts include second-yellow dismissals, direct red cards and any provider-specific card corrections, and how these are counted.
4. Whether the underlying provider(s) permit downloading, retaining and using these La Liga card counts for private non-commercial machine-learning training and untouched chronological validation.
5. Whether the project may retain and use derived model parameters and aggregate evaluation metrics for private non-commercial deployment.
6. Required attribution, retention, audit and deletion conditions.
7. Whether the relevant access and refresh remain free, with no subscription, payment card, trial or paid upgrade.

We will not redistribute raw data. Missing card values will remain missing; no cards will be inferred from scores, fouls, corners or bookmaker markets. If permission is not available, the rows will remain excluded from training.

A suitable response can be a link to the exact provider licence or a written authorisation that identifies the authorised licensor, competition, seasons, card fields, training scope and derived-model rights.

Thank you.
