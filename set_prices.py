"""
Set player prices from the points they have scored this season.

    python set_prices.py            # preview only: prints the price list and sanity checks, changes nothing
    python set_prices.py --apply    # save the prices

Run sync_stats.py until it says "0 matches to sync" first, so every finished match counts.
"""
import argparse
import statistics
from collections import Counter

from sqlalchemy import func

from app import create_app
from models import Fixture, Player, PlayerStat, Team, db
from pricing import PRICE_RANGE, rate_players

SQUAD = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}


def run(apply=False, force=False):
    unsynced = (Fixture.query.filter_by(status="FT")
                .filter(~Fixture.id.in_(db.session.query(PlayerStat.fixture_id))).count())
    if unsynced and not force:
        print(f"{unsynced} finished matches have no stats yet. Run sync_stats.py until it reports "
              f"0 matches to sync (or add --force to price with what we have).")
        return

    team_matches = Counter()
    for f in Fixture.query.filter_by(status="FT"):
        team_matches[f.home_team_id] += 1
        team_matches[f.away_team_id] += 1
    totals = {pid: (pts or 0, n) for pid, pts, n in
              db.session.query(PlayerStat.player_id, func.sum(PlayerStat.points), func.count(PlayerStat.id))
              .group_by(PlayerStat.player_id)}
    team_name = {t.id: t.name for t in Team.query.all()}

    players = Player.query.all()
    rows = [dict(id=p.id, position=p.position, points=totals.get(p.id, (0, 0))[0],
                 appearances=totals.get(p.id, (0, 0))[1], team_matches=team_matches[p.team_id]) for p in players]
    prices, expected = rate_players(rows)
    by_id = {p.id: p for p in players}
    pts = {r["id"]: r for r in rows}

    print("Price spread by position (only players who have played):")
    for pos, (lo, hi) in PRICE_RANGE.items():
        ps = sorted(prices[r["id"]] for r in rows if r["position"] == pos and r["appearances"] > 0)
        if ps:
            print(f"  {pos:<4} {len(ps):>3} players  min {ps[0]:.1f}  median {statistics.median(ps):.1f}  "
                  f"90th {ps[int(len(ps) * 0.9)]:.1f}  max {ps[-1]:.1f}   (range {lo}-{hi})")

    print("\nMost expensive players:")
    for pid in sorted(prices, key=lambda i: -prices[i])[:12]:
        p, r = by_id[pid], pts[pid]
        print(f"  {p.name:<28}{p.position:<5}{team_name.get(p.team_id, '?'):<26}{prices[pid]:>5.1f}   "
              f"{r['points']} pts in {r['appearances']} apps")

    def squad_cost(key, reverse):
        total = 0
        for pos, n in SQUAD.items():
            pool = sorted((r["id"] for r in rows if r["position"] == pos), key=key, reverse=reverse)[:n]
            total += sum(prices[i] for i in pool)
        return total

    dream = squad_cost(lambda i: expected[i], True)
    cheapest = squad_cost(lambda i: prices[i], False)
    print(f"\nBudget check (budget is 100.0):")
    print(f"  best 15 by expected points (2 GK, 5 DEF, 5 MID, 3 FWD) would cost {dream:.1f}")
    print(f"  cheapest possible valid 15 costs {cheapest:.1f}")
    print("  Good: dream squad above 100 (so choices matter) and cheapest well below it.")

    if apply:
        for p in players:
            p.price = prices[p.id]
        db.session.commit()
        print(f"\nSaved prices for {len(players)} players.")
    else:
        print("\nPreview only. Run with --apply to save these prices.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help="price even if some finished matches are unsynced")
    a = ap.parse_args()
    with create_app().app_context():
        run(a.apply, a.force)
