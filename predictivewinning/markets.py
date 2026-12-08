"""Probability engine for non-1X2 football markets.

Goal markets use independent Poisson team-goal rates. Corners/cards require
separately estimated event rates; they are never inferred from goal xG.
These are research estimates, not guarantees.
"""
from __future__ import annotations
from math import exp, factorial


def poisson_distribution(rate: float, max_events: int = 25) -> list[float]:
    if not 0 <= rate <= 30:
        raise ValueError("event rate must be between 0 and 30")
    values = [exp(-rate) * rate**k / factorial(k) for k in range(max_events + 1)]
    total = sum(values)
    return [p / total for p in values]


def _over_probability(rate: float, line: float) -> float:
    if line < 0 or float(line).is_integer():
        raise ValueError("Use a non-negative half-point line (for example 2.5)")
    dist = poisson_distribution(rate)
    return sum(p for count, p in enumerate(dist) if count > line)


def _need(rates: dict, key: str) -> float:
    if key not in rates:
        raise ValueError(f"Missing independently estimated rate: {key}")
    return float(rates[key])


def estimate_market_probability(market_type: str, selection: str, line: float | None, rates: dict) -> float:
    """Estimate a selection from its own feature model; calibrated outputs win when present."""
    market, pick = market_type.strip().lower(), selection.strip().lower()
    market_words = market.replace("_", " ").replace("-", " ")
    if "goal" in market_words and ("first 5" in market_words or "first five" in market_words):
        market = "first_5_minutes_goal"
    if market in {"first_5_minutes_goal", "first_5_minute_goal"}:
        p = _need(rates, "first5_goal_yes")
        if not 0 <= p <= 1: raise ValueError("Invalid first5_goal_yes probability")
        if pick in {"yes", "goal"}: return p
        if pick in {"no", "no goal"}: return 1.0 - p
        raise ValueError("Selection must be Yes/No or Goal/No Goal")
    goal_markets = {"total_goals", "home_team_goals", "away_team_goals",
                    "both_teams_to_score", "clean_sheet", "win_to_nil",
                    "total_goals_parity", "exact_score"}
    home = away = None
    if market in goal_markets:
        home, away = _need(rates, "home_xg"), _need(rates, "away_xg")
        if not (0.05 <= home <= 5 and 0.05 <= away <= 5):
            raise ValueError("home_xg and away_xg must each be between 0.05 and 5")

    rate_keys = {
        "total_goals": ("home_xg", "away_xg", "goals"),
        "home_team_goals": ("home_xg", None, "home_goals"),
        "away_team_goals": ("away_xg", None, "away_goals"),
        "total_corners": ("home_corners_rate", "away_corners_rate", "corners"),
        "home_corners": ("home_corners_rate", None, "home_corners"),
        "away_corners": ("away_corners_rate", None, "away_corners"),
        "total_cards": ("home_cards_rate", "away_cards_rate", "cards"),
        "home_cards": ("home_cards_rate", None, "home_cards"),
        "away_cards": ("away_cards_rate", None, "away_cards"),
        "first_half_total_goals": ("home_first_half_goals_rate", "away_first_half_goals_rate", "first_half_goals"),
        "second_half_total_goals": ("home_2h_xg", "away_2h_xg", "second_half_goals"),
    }
    if market in rate_keys:
        if line is None:
            raise ValueError("This market requires a line")
        first, second, feature = rate_keys[market]
        rate = _need(rates, first) + (_need(rates, second) if second else 0.0)
        over = _over_probability(rate, float(line))
        calibrated_key = f"{feature}_over_{str(float(line)).replace('.', '_')}"
        if calibrated_key in rates:
            over = float(rates[calibrated_key])
            if not 0 <= over <= 1:
                raise ValueError(f"Invalid calibrated probability: {calibrated_key}")
        if pick in {"over", "yes"}:
            return over
        if pick in {"under", "no"}:
            return 1.0 - over
        raise ValueError("Selection must be Over or Under")

    if market == "both_teams_to_score":
        p = (1 - exp(-home)) * (1 - exp(-away))
        if pick in {"yes", "both score"}: return p
        if pick in {"no", "not both"}: return 1 - p
    elif market == "clean_sheet":
        if pick in {"home", "home team"}: return exp(-away)
        if pick in {"away", "away team"}: return exp(-home)
    elif market == "win_to_nil":
        hp, ap = poisson_distribution(home, 20), poisson_distribution(away, 20)
        if pick in {"home", "home team"}: return sum(hp[h] * ap[0] for h in range(1, 21))
        if pick in {"away", "away team"}: return sum(ap[a] * hp[0] for a in range(1, 21))
    elif market == "total_goals_parity":
        dist = poisson_distribution(home + away)
        even = sum(p for n, p in enumerate(dist) if n % 2 == 0)
        if pick == "even": return even
        if pick == "odd": return 1 - even
    elif market == "exact_score":
        if "-" not in pick: raise ValueError("Exact score selection must look like '2-1'")
        h, a = (int(v.strip()) for v in pick.split("-", 1))
        if not (0 <= h <= 20 and 0 <= a <= 20): raise ValueError("Exact score must be between 0 and 20 goals per team")
        return poisson_distribution(home, 20)[h] * poisson_distribution(away, 20)[a]
    raise ValueError(f"Unsupported market/selection: {market_type} / {selection}")

def market_catalog(rates: dict) -> list[dict]:
    definitions = [
        ("total_goals", "Over", 1.5), ("total_goals", "Over", 2.5),
        ("total_goals", "Over", 3.5), ("total_goals", "Under", 2.5),
        ("total_goals", "Under", 3.5),
        ("home_team_goals", "Over", 0.5), ("home_team_goals", "Over", 1.5),
        ("away_team_goals", "Over", 0.5), ("away_team_goals", "Over", 1.5),
        ("both_teams_to_score", "Yes", None), ("both_teams_to_score", "No", None),
        ("clean_sheet", "Home", None), ("clean_sheet", "Away", None),
        ("win_to_nil", "Home", None), ("win_to_nil", "Away", None),
        ("total_goals_parity", "Odd", None), ("total_goals_parity", "Even", None),
        ("exact_score", "1-0", None), ("exact_score", "2-0", None),
        ("exact_score", "2-1", None), ("exact_score", "1-2", None),
    ]
    optional = [
        ("total_corners", "home_corners_rate", 7.5, 10.5),
        ("total_cards", "home_cards_rate", 3.5, 5.5),
        ("first_half_total_goals", "home_first_half_goals_rate", 0.5, 1.5),
        ("second_half_total_goals", "home_2h_xg", 0.5, 1.5),
    ]
    if "first5_goal_yes" in rates:
        definitions.extend([("first_5_minutes_goal", "Yes", None), ("first_5_minutes_goal", "No", None)])
    for market, key, over_line, under_line in optional:
        if key in rates:
            definitions.extend([(market, "Over", over_line), (market, "Under", under_line)])
    output = []
    for market, selection, line in definitions:
        try:
            probability = estimate_market_probability(market, selection, line, rates)
        except ValueError:
            continue
        output.append({"market_type": market, "selection": selection, "line": line,
                       "probability": round(probability, 6)})
    return output
