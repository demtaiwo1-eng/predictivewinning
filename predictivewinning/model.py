"""Transparent football probability utilities. Estimates are not guarantees."""
from math import exp, factorial
from typing import Iterable


def poisson_pmf(k: int, rate: float) -> float:
    if rate < 0:
        raise ValueError("rate must be non-negative")
    return exp(-rate) * (rate ** k) / factorial(k)


def goal_matrix(home_xg: float, away_xg: float, max_goals: int = 10):
    if not (0.05 <= home_xg <= 5 and 0.05 <= away_xg <= 5):
        raise ValueError("expected goals must be between 0.05 and 5")
    hp = [poisson_pmf(i, home_xg) for i in range(max_goals + 1)]
    ap = [poisson_pmf(i, away_xg) for i in range(max_goals + 1)]
    return [[h * a for a in ap] for h in hp]


def market_probabilities(home_xg: float, away_xg: float) -> dict:
    matrix = goal_matrix(home_xg, away_xg)
    home = draw = away = over15 = over25 = over35 = btts = 0.0
    under35 = 0.0
    for h, row in enumerate(matrix):
        for a, p in enumerate(row):
            if h > a: home += p
            elif h == a: draw += p
            else: away += p
            if h + a >= 2: over15 += p
            if h + a >= 3: over25 += p
            if h + a >= 4: over35 += p
            if h > 0 and a > 0: btts += p
            if h + a <= 3: under35 += p
    total = home + draw + away
    return {
        "home_win": home / total, "draw": draw / total, "away_win": away / total,
        "over_1_5": over15, "over_2_5": over25, "over_3_5": over35,
        "under_3_5": under35, "btts_yes": btts,
        "home_or_draw": (home + draw) / total,
        "away_or_draw": (away + draw) / total,
    }


def implied_probability(decimal_odds: float) -> float:
    if decimal_odds <= 1:
        raise ValueError("decimal odds must be greater than 1")
    return 1.0 / decimal_odds


def expected_value(probability: float, decimal_odds: float) -> float:
    if not 0 <= probability <= 1 or decimal_odds <= 1:
        raise ValueError("invalid probability or odds")
    return probability * decimal_odds - 1.0


def accumulator_odds(legs: Iterable[float]) -> float:
    product = 1.0
    count = 0
    for odd in legs:
        if odd <= 1:
            raise ValueError("each decimal odd must be greater than 1")
        product *= odd
        count += 1
    if not count:
        raise ValueError("at least one leg is required")
    return product


def independent_accumulator_probability(probabilities: Iterable[float]) -> float:
    """Naive independence baseline only; correlated legs need a joint model."""
    result = 1.0
    count = 0
    for probability in probabilities:
        if not 0 <= probability <= 1:
            raise ValueError("probabilities must be between 0 and 1")
        result *= probability
        count += 1
    if not count:
        raise ValueError("at least one probability is required")
    return result
