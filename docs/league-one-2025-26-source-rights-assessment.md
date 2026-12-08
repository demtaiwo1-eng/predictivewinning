# League One 2025/26 result-source assessment

Status: **blocked pending upstream provenance and rights confirmation**.

## Existing CC0 baseline

The OpenFootball import remains the only source currently approved for the goal-results training pipeline. Its immutable source snapshots, archive checksums and fixture-level provenance are recorded by the CC0 refresh workflow. The latest successful snapshot still has an incomplete 2025/26 League One season: 340 labelled fixtures out of 541 fixtures in the expected regular-season window, with the latest label dated 2026-02-07.

Do not infer scores for missing fixtures, and do not treat future, postponed, abandoned or awarded fixtures as played matches without explicit status and source evidence.

## Candidate investigated: England-football-results

- Repository: https://github.com/seanelvidge/England-football-results
- Results file: `League_Results.csv`
- Maintainer's stated database compilation licence: CC BY 4.0.
- Potential coverage: repository README states that results are maintained through 2026-12-06 and include the top four English tiers.
- Important limitation: the licence file says the CC BY 4.0 grant covers only copyright/database rights the maintainer holds in the compilation and original contributions. It explicitly does not relicense third-party material. The repository acknowledges multiple upstream sources, including Football-Data.co.uk and BBC.

**Decision: do not import this candidate into model training yet.** The public licence statement is not sufficient to establish the rights for every 2025/26 League One result row or the intended machine-learning training and derived-model deployment uses. The underlying per-row source provenance and any applicable upstream restrictions must first be clarified.

A public clarification request was opened with the maintainer:
https://github.com/seanelvidge/England-football-results/issues/8

Requested confirmation covers:
1. Per-source provenance for 2025/26 League One rows.
2. Whether match score/date/team fields were independently collected or copied from upstream datasets.
3. Whether CC BY 4.0 reuse rights cover ML training and derived-model deployment for the relevant rows, or whether separate upstream permissions are required.
4. A pinned revision or checksum for reproducibility.

If the maintainer confirms only some rows are independently sourced or cleared, import only those rows with row-level provenance and retain the others as excluded. A blanket repository-level permission must not override explicit third-party restrictions.

## Required acceptance gates before import

- Written rights evidence covers the exact result fields and intended use (including ML training and derived-model deployment).
- A pinned immutable commit/revision and SHA-256 snapshot checksum are recorded.
- Each imported fixture has source ID, source URL, licence, source file or upstream reference, source match ID, and immutable snapshot provenance.
- Fixtures are reconciled against the existing competition schedule using date, normalized home/away identities and explicit match status. Conflicts and ambiguous matches are quarantined, not auto-merged.
- Only observed full-time goals are imported. No corners, cards, first-five-minute or other event labels are inferred from score data.
- The untouched chronological holdout is rerun after import; no model, calibration, split, threshold or test-set rule is changed.
- The seven-day all-sports live scanner and exact fresh SportyBet market/price reconciliation are run independently after historical-data acceptance.

Until all applicable gates pass, the 2025/26 League One completeness gate stays fail-closed and no selection can be approved from this incomplete season.
