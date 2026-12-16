"""Run with:  python -m unittest test_scoring.py -v"""
import unittest
from types import SimpleNamespace as NS

from scoring import score_player
from sync_stats import build_stat_rows


class ScoreTests(unittest.TestCase):
    def pts(self, *a, **k):
        return score_player(*a, **k)[0]

    def test_defender_big_game(self):
        total, lines, clean = score_player("DEF", 90, goals=1, assists=1)
        self.assertEqual(total, 2 + 6 + 3 + 4)
        self.assertTrue(clean)
        self.assertEqual([l for l, _ in lines][0], "Played 90 minutes")

    def test_goal_values_by_position(self):
        self.assertEqual([self.pts(p, 90, goals=1, conceded=1) for p in ("GK", "DEF", "MID", "FWD")], [8, 8, 7, 6])

    def test_clean_sheet_rules(self):
        self.assertEqual(self.pts("GK", 90), 6)             # 2 + 4
        self.assertEqual(self.pts("DEF", 59), 0)            # under 60: no minutes points, no clean sheet
        self.assertEqual(self.pts("DEF", 90, conceded=1), 2)
        self.assertEqual(self.pts("MID", 90), 2)            # midfielders get none
        self.assertEqual(self.pts("FWD", 90), 2)

    def test_cards_and_mistakes(self):
        self.assertEqual(self.pts("FWD", 90, yellows=1), 1)
        self.assertEqual(self.pts("FWD", 70, reds=1), 2 - 3)
        self.assertEqual(self.pts("FWD", 70, yellows=1, reds=1), 2 - 3)  # sending-off replaces the yellow
        self.assertEqual(self.pts("MID", 90, own_goals=1, pens_missed=1), 2 - 2 - 2)

    def test_did_not_play(self):
        self.assertEqual(score_player("FWD", 0, goals=3), (0, [], False))


def lineup(pid, team, **stats):
    return {"player_id": pid, "team_id": team, "details": [
        {"type": {"developer_name": k}, "data": {"value": v}} for k, v in stats.items()]}


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.players = {1: NS(id=11, name="Keeper", position="GK"), 2: NS(id=12, name="Back", position="DEF"),
                        3: NS(id=13, name="Striker", position="FWD"), 4: NS(id=14, name="Rival", position="DEF")}

    def test_match_is_scored_and_checked(self):
        detail = {
            "lineups": [
                lineup(1, 100, MINUTES_PLAYED=90),
                lineup(2, 100, MINUTES_PLAYED=90, YELLOWCARDS=1),
                lineup(3, 100, MINUTES_PLAYED=80, GOALS=1, ASSISTS=0),
                lineup(4, 200, MINUTES_PLAYED=90, GOALS_CONCEDED=1),
                lineup(99, 200, MINUTES_PLAYED=90),   # unknown player
                lineup(1, 100),                       # unused sub, no minutes
            ],
            "events": [{"type": {"developer_name": "YELLOWCARD"}, "player_id": 2}],
        }
        rows, rep = build_stat_rows(detail, 1, 0, 100, 200, self.players)
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["Keeper"]["points"], 6)        # 2 + clean sheet 4
        self.assertEqual(by["Back"]["points"], 2 + 4 - 1)  # yellow counted once even though stat and event agree
        self.assertEqual(by["Striker"]["points"], 2 + 4)
        self.assertEqual(by["Rival"]["points"], 2)
        self.assertEqual(rep["unknown_players"], 1)
        self.assertEqual(rep["goals_ok"], 1)
        self.assertEqual((rep["cs_checked"], rep["cs_mismatch"]), (3, 0))

    def test_events_fill_gaps_and_mismatch_is_flagged(self):
        detail = {"lineups": [lineup(3, 100, MINUTES_PLAYED=90), lineup(4, 200, MINUTES_PLAYED=90)],
                  "events": [{"type": {"developer_name": "REDCARD"}, "player_id": 3},
                             {"type": {"developer_name": "OWNGOAL"}, "player_id": 4}]}
        rows, rep = build_stat_rows(detail, 1, 0, 100, 200, self.players)
        by = {r["name"]: r for r in rows}
        self.assertEqual(by["Striker"]["reds"], 1)
        self.assertEqual(by["Rival"]["own_goals"], 1)
        self.assertEqual(rep["goals_ok"], 1)   # 1 own goal accounts for the 1-0 scoreline
        rows, rep = build_stat_rows(detail, 3, 0, 100, 200, self.players)
        self.assertEqual(rep["goals_ok"], 0)


if __name__ == "__main__":
    unittest.main()
