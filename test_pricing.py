"""Run with:  python -m unittest test_pricing.py -v"""
import unittest

from pricing import PRICE_RANGE, rate_players


def row(i, pos, points, apps, matches=16):
    return dict(id=i, position=pos, points=points, appearances=apps, team_matches=matches)


class PricingTests(unittest.TestCase):
    def test_better_players_cost_more_and_stay_in_range(self):
        rows = [row(i, "MID", pts, 16) for i, pts in enumerate(range(20, 140, 6), 1)]
        prices, _ = rate_players(rows)
        ordered = [prices[r["id"]] for r in sorted(rows, key=lambda r: r["points"])]
        self.assertEqual(ordered, sorted(ordered))
        lo, hi = PRICE_RANGE["MID"]
        self.assertTrue(all(lo <= p <= hi for p in ordered))
        self.assertEqual(ordered[0], lo)
        self.assertEqual(ordered[-1], hi)

    def test_never_played_gets_minimum(self):
        rows = [row(1, "FWD", 0, 0), row(2, "FWD", 50, 10), row(3, "FWD", 80, 12)]
        prices, _ = rate_players(rows)
        self.assertEqual(prices[1], PRICE_RANGE["FWD"][0])

    def test_small_sample_is_damped(self):
        # one hot game (12 pts in 1 match) should not beat steady 70 pts over 12 matches
        rows = [row(1, "DEF", 12, 1), row(2, "DEF", 70, 12), row(3, "DEF", 30, 12), row(4, "DEF", 45, 12)]
        prices, expected = rate_players(rows)
        self.assertGreater(prices[2], prices[1])
        self.assertGreater(expected[2], expected[1])

    def test_each_position_uses_its_own_range(self):
        rows = [row(1, "GK", 90, 16), row(2, "GK", 10, 16), row(3, "FWD", 90, 16), row(4, "FWD", 10, 16)]
        prices, _ = rate_players(rows)
        self.assertEqual(prices[1], PRICE_RANGE["GK"][1])
        self.assertEqual(prices[3], PRICE_RANGE["FWD"][1])


if __name__ == "__main__":
    unittest.main()
