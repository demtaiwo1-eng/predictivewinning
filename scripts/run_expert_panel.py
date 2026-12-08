"""Forty-perspective analytical review panel for qualified football selections.

These are deterministic software reviewers, not human professionals. The panel
adds scrutiny; it cannot override source, model, exact-market, freshness or EV gates.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

PANEL_SIZE = 40
TEAM_SIZE = 10
TEAM_PASS_COUNT = 8
MAX_SELECTIONS = 12


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _aware_future(value, now):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.tzinfo is not None and parsed > now
    except (TypeError, ValueError):
        return False


def _check(name, passed, reason, critical=False):
    return {"review": name, "passed": bool(passed), "reason": reason, "critical": critical}


def review_selection(row, now=None):
    now = now or datetime.now(timezone.utc)
    p = _number(row.get("model_probability"))
    odds = _number(row.get("odds"))
    ev = _number(row.get("expected_value"))
    gate = row.get("model_validation") if isinstance(row.get("model_validation"), dict) else {}
    test_n = _number(gate.get("test_matches"))
    cal_n = _number(gate.get("calibration_matches"))
    brier = _number(gate.get("brier"))
    baseline_brier = _number(gate.get("baseline_brier"))
    logloss = _number(gate.get("log_loss"))
    baseline_logloss = _number(gate.get("baseline_log_loss"))
    ece = _number(gate.get("ece"))
    age = _number(gate.get("data_age_days"))
    identity = all(str(row.get(k) or "").strip() for k in ("event_id", "market_id", "outcome_id"))
    teams = bool(str(row.get("home_team") or "").strip() and str(row.get("away_team") or "").strip())
    fixture = teams and bool(str(row.get("competition") or "").strip()) and _aware_future(row.get("kickoff"), now)
    market_text = str(row.get("market_name") or "").strip()
    market_key = str(row.get("model_market_key") or "").strip()
    expected_ev = p * odds - 1 if p is not None and odds is not None else None
    implied = 1 / odds if odds and odds > 1 else None

    statisticians = [
        _check("S01 validation gate", gate.get("passed") is True, "Market-specific historical validation must pass.", True),
        _check("S02 holdout sample", test_n is not None and test_n >= 50, "At least 50 out-of-sample matches are required.", True),
        _check("S03 calibration sample", cal_n is not None and cal_n >= 30, "At least 30 calibration observations are required.", True),
        _check("S04 Brier baseline", brier is not None and baseline_brier is not None and brier < baseline_brier, "Brier score must beat the training-rate baseline.", True),
        _check("S05 log-loss baseline", logloss is not None and baseline_logloss is not None and logloss < baseline_logloss, "Log loss must beat the training-rate baseline.", True),
        _check("S06 calibration error", ece is not None and ece <= 0.05, "Expected calibration error must be no greater than 0.05.", True),
        _check("S07 data freshness", age is not None and 0 <= age <= 365, "Training evidence must be no older than 365 days.", True),
        _check("S08 finite holdout metrics", all(x is not None and x >= 0 for x in (brier, baseline_brier, logloss, baseline_logloss, ece)), "All reported validation metrics must be finite and non-negative.", True),
        _check("S09 exact model-market key", bool(market_key), "A named market-specific model key is required.", True),
        _check("S10 adequate holdout and calibration", test_n is not None and cal_n is not None and test_n >= 50 and cal_n >= 30, "Both holdout and calibration samples must meet minimums.", True),
    ]
    probabilities = [
        _check("P01 probability bounds", p is not None and 0 < p < 1, "Independent probability must be strictly between zero and one.", True),
        _check("P02 price bounds", odds is not None and 2.80 <= odds <= 3.60, "Decimal odds must remain within 2.80–3.60.", True),
        _check("P03 positive expected value", ev is not None and ev > 0, "Expected value must be positive.", True),
        _check("P04 expected-value recomputation", expected_ev is not None and ev is not None and math.isclose(expected_ev, ev, rel_tol=0, abs_tol=0.002), "Reported EV must agree with probability × odds − 1.", True),
        _check("P05 implied probability", implied is not None and 0 < implied < 1, "Market-implied probability must be calculable.", True),
        _check("P06 independent edge", p is not None and implied is not None and p > implied, "Independent probability must exceed raw implied probability.", True),
        _check("P07 probability precision", p is not None and abs(p - round(p, 6)) <= 0.000001, "Probability must be a finite, reproducible decimal estimate."),
        _check("P08 positive gross return", expected_ev is not None and expected_ev > 0, "Recomputed gross expected return must be positive.", True),
        _check("P09 no missing price", odds is not None, "A numeric decimal price is required.", True),
        _check("P10 no missing estimate", p is not None, "An independent probability estimate is required.", True),
    ]
    mathematicians = [
        _check("M01 finite probability", p is not None, "Probability must be finite.", True),
        _check("M02 finite odds", odds is not None, "Odds must be finite.", True),
        _check("M03 payout arithmetic", odds is not None and odds > 1, "Decimal payout multiplier must exceed one.", True),
        _check("M04 EV identity", expected_ev is not None and ev is not None and math.isclose(expected_ev, ev, rel_tol=0, abs_tol=0.002), "Expected-value identity must reconcile.", True),
        _check("M05 break-even threshold", p is not None and odds is not None and p > 1 / odds, "Estimated probability must exceed the break-even probability.", True),
        _check("M06 bounded probability", p is not None and 0 <= p <= 1, "Probability must be bounded."),
        _check("M07 bounded price band", odds is not None and 2.80 <= odds <= 3.60, "Price must satisfy the requested band.", True),
        _check("M08 no NaN or infinity", all(x is not None for x in (p, odds, ev)), "No non-finite numerical values are permitted.", True),
        _check("M09 reproducible edge", expected_ev is not None and round(expected_ev, 6) == round(ev, 6) if ev is not None and expected_ev is not None else False, "Recomputed edge must be reproducible."),
        _check("M10 positive edge margin", expected_ev is not None and expected_ev > 0, "Mathematical edge must remain positive.", True),
    ]
    game_analysts = [
        _check("G01 identified fixture", identity and teams, "Fixture and exact event identity must be present.", True),
        _check("G02 named competition", bool(str(row.get("competition") or "").strip()), "Competition context must be identified.", True),
        _check("G03 future kickoff", _aware_future(row.get("kickoff"), now), "Kickoff must be timezone-aware and in the future.", True),
        _check("G04 named market", bool(market_text), "The football market must be explicitly named.", True),
        _check("G05 exact outcome", bool(str(row.get("outcome_id") or "").strip() and str(row.get("selection") or "").strip()), "Outcome ID and selection label must be present.", True),
        _check("G06 model-market fit", bool(market_key), "A model designed for this exact market is required.", True),
        _check("G07 team context", teams, "Both competing teams must be identified.", True),
        _check("G08 no result-market substitution", "match_winner" not in market_key.casefold() and "1x2" not in market_key.casefold(), "This engine is for its supported event markets, not a substituted 1X2 pick.", True),
        _check("G09 line context", "specifier" in row, "Market line/specifier field must be explicitly represented; empty is valid for unsplit markets."),
        _check("G10 no unsupported tactical claim", bool(gate.get("passed") is True), "No tactical, injury or lineup claims are inferred without sourced evidence.", True),
    ]

    teams_out = {
        "statisticians": statisticians,
        "probability_analysts": probabilities,
        "mathematicians": mathematicians,
        "game_analysts": game_analysts,
    }
    team_results = {}
    for team, checks in teams_out.items():
        passed = sum(item["passed"] for item in checks)
        critical_failures = [item["review"] for item in checks if item["critical"] and not item["passed"]]
        team_results[team] = {
            "reviewer_count": TEAM_SIZE,
            "passed_reviews": passed,
            "failed_reviews": TEAM_SIZE - passed,
            "required_passes": TEAM_PASS_COUNT,
            "critical_failures": critical_failures,
            "passed": passed >= TEAM_PASS_COUNT and not critical_failures,
            "reviews": checks,
        }

    overall = all(item["passed"] for item in team_results.values())
    return {
        "panel_size": PANEL_SIZE,
        "panel_type": "40 deterministic software review perspectives; not human reviewers",
        "selection_identity": {k: row.get(k) for k in ("event_id", "market_id", "specifier", "outcome_id")},
        "team_results": team_results,
        "passed": overall,
        "booking_authorization": False,
        "wager_placed": False,
        "limitations": [
            "The panel only evaluates evidence supplied to it; it does not independently fetch team news, injuries, lineups or tactical reports.",
            "A panel pass cannot override live-source, exact-market, freshness, model-validation or price-reconciliation gates.",
            "Review perspectives are software checks, not claims of human expertise or 35 years of professional experience.",
        ],
    }


def review_selections(rows, now=None):
    """Review up to 12 exact-gate-eligible selections; never pad the shortlist."""
    reports = [review_selection(row, now=now) for row in rows[:MAX_SELECTIONS]]
    approved = [report for report in reports if report["passed"]]
    return {
        "panel_size": PANEL_SIZE,
        "reviewed_selection_count": len(reports),
        "panel_passed_count": len(approved),
        "maximum_selection_count": MAX_SELECTIONS,
        "reports": reports,
        "approved_selections": [rows[i] for i, report in enumerate(reports) if report["passed"]],
        "booking_authorization": False,
        "wager_placed": False,
    }
