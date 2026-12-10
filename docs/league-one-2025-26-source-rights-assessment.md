# League One 2025/26 result-source assessment

Status: **owner-attested written permission received; controlled import enabled**.

## Permission and attribution basis

The application owner has confirmed receipt of the source maintainer's written clarification and permission for use in the application, including the intended results research and model-training workflow. The private correspondence is retained by the owner and is not reproduced in this public repository. The import records the owner's permission reference rather than publishing private correspondence.

The maintainer's published licence is CC BY 4.0 for rights held by the maintainer. The source README also requires attribution and retention of applicable upstream credits. The import therefore preserves a source identifier, immutable commit, downloaded-file SHA-256, source file, fixture identity, licence/permission reference and attribution. Only the 2025/26 League One full-time score fields are imported. Expunged results are excluded from the standings-oriented model dataset.

Required attribution:

> English Football League Data, compiled and maintained by Sean Elvidge. Source: https://github.com/seanelvidge/England-football-results. Licence: CC BY 4.0. Additional written permission confirmed to the application owner.

## Candidate and scope

- Repository: https://github.com/seanelvidge/England-football-results
- Results file: `League_Results.csv`
- Season: `2025/2026`
- Competition: League One, tier 3
- Allowed labels: observed full-time home and away goals only
- Excluded: expunged rows, corners, cards, first-five-minute events and all unobserved event statistics

## Import integrity gates

- Download the source file from an immutable 40-character commit SHA.
- Calculate and verify the downloaded CSV SHA-256.
- Require exact season, League One division and tier 3.
- Exclude `Expunged=1`; reject invalid flags, dates, scores and duplicate fixture identities.
- Preserve source and permission provenance on every imported fixture.
- Reconcile imported results against the competition fixture schedule; quarantine ambiguous or conflicting matches.
- Run the untouched chronological holdout. No model, calibration, split, threshold or final-test policy may be changed.
- Keep the current-season completeness gate fail-closed until fixture reconciliation proves the required coverage.

Permission enables the controlled import; it does not waive data-integrity, holdout, calibration or live-price approval gates.
