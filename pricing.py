"""
Turn season performance into fantasy prices. Pure functions, covered by test_pricing.py.

Idea: a price should reflect how many points a player is *expected* to score per gameweek.
So we use points per match his team has played (a player who sits on the bench scores 0 in those
games), nudged towards the average for his position so that one lucky game doesn't make a
bargain player expensive. Then we spread the players of each position across a price range.
"""

PRICE_RANGE = {"GK": (4.0, 6.0), "DEF": (4.0, 7.5), "MID": (4.5, 12.5), "FWD": (4.5, 12.5)}
PRICE_SHAPE = 2.0   # above 1: only the very best are expensive, most players stay cheap
SHRINK = 5          # "pretend he also has 5 average matches", damps small samples


def expected_points(points, team_matches, prior):
    return (points + SHRINK * prior) / (team_matches + SHRINK)


def rate_players(rows):
    """
    rows: dicts with id, position, points, team_matches, appearances.
    Returns ({id: price}, {id: expected points per match}).
    Players who never played get the minimum price for their position.
    """
    prices, expected = {}, {}
    for pos, (lo, hi) in PRICE_RANGE.items():
        group = [r for r in rows if r["position"] == pos]
        for r in group:
            prices[r["id"]], expected[r["id"]] = lo, 0.0
        active = [r for r in group if r["appearances"] > 0 and r["team_matches"] > 0]
        if not active:
            continue
        prior = sum(r["points"] / r["team_matches"] for r in active) / len(active)
        ranked = sorted((expected_points(r["points"], r["team_matches"], prior), r["id"]) for r in active)
        n = len(ranked)
        for rank, (exp, pid) in enumerate(ranked):
            share = rank / (n - 1) if n > 1 else 0.5
            prices[pid] = round(lo + (hi - lo) * share ** PRICE_SHAPE, 1)
            expected[pid] = exp
    return prices, expected
