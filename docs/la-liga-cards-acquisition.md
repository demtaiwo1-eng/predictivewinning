# La Liga cards Over 2.5 — source acquisition and admission

## Pre-quarantine candidate-model gap

The latest independent-event model artifact reports for `ESP_1_la-liga`:

- 32 untouched chronological test matches (minimum 50; gap 18)
- 19 calibration matches (minimum 30; gap 11)
- Brier 0.109644 versus 0.114331 training-rate baseline
- Log loss 0.370276 versus 0.394323 training-rate baseline
- ECE 0.032983 (limit 0.05)
- Latest labelled date 2026-12-07

The configured quality comparisons on that pre-quarantine candidate model passed; sample size and calibration count did not. Those labels were not admitted to the current model because field-level source and upstream ML rights were not verified. These figures are acquisition diagnostics, not live-market approval.

## Current model state after quarantine

The latest refresh quarantined all 151 La Liga card candidate rows before model training. The current model therefore has **0 admitted La Liga card labels, 0 calibration matches and 0 untouched test matches** for cards. The La Liga `cards_over_2_5` gate is false with the reason `no independently labelled market history`. This is intentional fail-closed behaviour until written source permission is verified.

## Candidate data source review

The current public candidate is [open-matchday](https://github.com/oladeeayo/open-matchday). Its La Liga 2026/27 results file includes yellow and red card columns. The first archived candidate audit found 151 complete La Liga card rows, all marked with row provider `fixturedl`; the chronological candidate split contained 87 training, 32 calibration-window and 32 test-window matches. After applying the production model's 100-labelled-match availability floor and same-day batching, only 19 calibration predictions were usable and 32 test predictions were usable. The effective gaps are therefore 11 calibration matches and 18 untouched test matches. The repository's [data dictionary](https://github.com/oladeeayo/open-matchday/blob/master/DATA_DICTIONARY.md) says its `source` field identifies the winning provider for the row. Its [disclaimer](https://github.com/oladeeayo/open-matchday/blob/master/DISCLAIMER.md) says the compilation is informational/non-commercial and that upstream provider terms remain applicable.

The repository's data README says cards are supplied only where a free provider covers them (Football-Data.co.uk or OpenLigaDB); OpenLigaDB's documented coverage is German leagues, so Football-Data.co.uk is the only plausible listed card-stat source for La Liga. That is a source inference, not field-level proof: the row-level `fixturedl` marker is not sufficient evidence that the same provider supplied each card field. The project's League One source-rights registry already blocks Football-Data.co.uk for AI/ML training. Accordingly, the new candidate audit counts complete rows and reports provider markers, but admits **zero** of those rows to training until field-level source and rights are verified.

Other reviewed candidates:
- **Football-Data.co.uk:** project registry marks its data blocked for ML training; do not use.
- **ESPN / FotMob:** no source-specific permission for this project's card-label ML training and derived-model deployment has been established; do not use pending permission.
- **fixturedownload.com:** its public fixture/result availability does not by itself establish rights to card-stat fields or ML training.
- **Pappalardo & Massucco / Wyscout (2017/18):** CC BY 4.0 event data can support attributed historical research, but its La Liga sample is too old to satisfy the current 365-day freshness gate. It cannot fill the recent holdout gap.

## Permission required before import

The source owner and each upstream card-stat provider must confirm:
1. Exact La Liga seasons and match coverage.
2. The source that supplied each yellow-card and red-card value, with row-level or field-level provenance.
3. The exact card definition, including second-yellow dismissals and direct reds.
4. Permission to download, retain, and use the labels for ML training and chronological validation.
5. Permission to retain and deploy derived model parameters for this project's declared private/non-commercial scope.
6. Attribution, retention, redistribution, audit and deletion requirements.
7. Whether ongoing refresh is free and requires no subscription, payment card or paid upgrade.

Do not infer a zero from a missing field. Do not infer cards from goals, fouls, corners, or bookmaker markets. Do not use the candidate source as a training label until the permission evidence is recorded in the source registry.

## Acquisition workflow

The refresh workflow resolves and pins the exact open-matchday Git commit, preserves the ZIP archive, computes its SHA-256, and runs `scripts/audit_la_liga_cards_candidates.py`. The report includes complete candidate rows, season-specific chronological split counts, provider-marker counts, and the remaining 50-test / 30-calibration gaps. Before model training, `scripts/quarantine_unverified_la_liga_cards.py` removes the unverified La Liga card fields from the training copy while preserving goals, corners and other independently observed fields. The original candidate archive remains available only to the rights/coverage audit. The live market stays disabled until source admission and every independent model gate pass.

The approval thresholds are unchanged. The target is at least 50 untouched chronological test matches and 30 calibration matches, Brier and log loss better than the training-rate baseline, ECE no greater than 0.05, and a latest eligible label no older than 365 days.
