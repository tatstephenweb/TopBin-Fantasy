"""Run with:  python -m unittest test_squads.py -v   (throwaway in-memory database)"""
import json
import re
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

from app import create_app
from models import (Competition, Fixture, Gameweek, Player, PlayerStat, Squad, SquadPlayer, Team, User, db)
from squads import SQUAD_SIZE, default_lineup, validate_squad

PRICE = {"GK": 5.0, "DEF": 5.5, "MID": 7.0, "FWD": 8.0}
SHAPE = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}


def fake_players():
    """15 valid players spread over 5 clubs (3 each) for the pure-rule tests."""
    out, i = [], 0
    for pos, n in SHAPE.items():
        for _ in range(n):
            out.append(NS(id=i + 1, position=pos, price=PRICE[pos], team_id=i % 5))
            i += 1
    return out


class RuleTests(unittest.TestCase):
    def check(self, players, ids=None):
        by_id = {p.id: p for p in players}
        return validate_squad(ids if ids is not None else [p.id for p in players], by_id, {})

    def test_valid_squad(self):
        self.assertEqual(self.check(fake_players()), [])

    def test_wrong_size_and_duplicates(self):
        ps = fake_players()
        self.assertIn("exactly 15", self.check(ps, [p.id for p in ps][:14])[0])
        self.assertIn("twice", self.check(ps, [1] * 15)[0])
        self.assertIn("don't exist", self.check(ps, [p.id for p in ps][:14] + [999])[0])

    def test_composition(self):
        ps = fake_players()
        ps[0].position = "DEF"          # 1 GK, 6 DEF
        errors = self.check(ps)
        self.assertEqual(len(errors), 2)
        self.assertTrue(any("2 goalkeepers" in e for e in errors) and any("5 defenders" in e for e in errors))

    def test_budget(self):
        ps = fake_players()
        for p in ps:
            p.price = 7.0               # 105 in total
        self.assertTrue(any("over the 100" in e for e in self.check(ps)))
        for p in ps:
            p.price = 100 / 15          # right on the limit passes
        self.assertEqual(self.check(ps), [])

    def test_max_three_per_club(self):
        ps = fake_players()
        for p in ps[:4]:
            p.team_id = 0
        self.assertTrue(any("Max 3 players from one club" in e for e in self.check(ps)))

    def test_default_lineup_is_442(self):
        starters = default_lineup(fake_players())
        by = {p.id: p.position for p in fake_players()}
        counts = {pos: sum(1 for i in starters if by[i] == pos) for pos in SHAPE}
        self.assertEqual(counts, {"GK": 1, "DEF": 4, "MID": 4, "FWD": 2})


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "TESTING": True,
                               "WTF_CSRF_ENABLED": False})
        self.client = self.app.test_client()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with self.app.app_context():
            comp = Competition(api_id=8, name="Premier League", season=2026)
            db.session.add(comp)
            db.session.flush()
            teams = [Team(api_id=i, competition_id=comp.id, name=f"Club {i}", code=f"C{i}") for i in range(1, 7)]
            db.session.add_all(teams)
            db.session.flush()
            n = 0
            for t in teams:
                for pos, cnt in SHAPE.items():
                    for _ in range(cnt):
                        n += 1
                        db.session.add(Player(api_id=n, team_id=t.id, name=f"First Last{n}", position=pos, price=PRICE[pos]))
            past = Gameweek(season=2026, number=1, start_date=(now - timedelta(days=14)).date(), deadline=now - timedelta(days=13))
            nxt = Gameweek(season=2026, number=2, start_date=(now + timedelta(days=2)).date(), deadline=now + timedelta(days=3))
            db.session.add_all([past, nxt])
            db.session.flush()
            db.session.add_all([
                Fixture(api_id=1, competition_id=comp.id, gameweek_id=past.id, home_team_id=teams[0].id, away_team_id=teams[1].id,
                        kickoff=now - timedelta(days=13), status="FT", home_goals=1, away_goals=0),
                Fixture(api_id=2, competition_id=comp.id, gameweek_id=nxt.id, home_team_id=teams[2].id, away_team_id=teams[0].id,
                        kickoff=now + timedelta(days=3), status="NS"),
            ])
            db.session.flush()
            first = Player.query.first()
            db.session.add(PlayerStat(player_id=first.id, fixture_id=Fixture.query.first().id, minutes=90, points=8))
            db.session.commit()
        self.client.post("/register", data={"username": "tat_01", "email": "t@e.com", "password": "longenough1", "confirm": "longenough1"})

    def valid_ids(self):
        """A legal squad: 2 GK, 5 DEF, 5 MID, 3 FWD with no more than 3 players from any club."""
        with self.app.app_context():
            per_club, ids = {}, []
            for pos, n in SHAPE.items():
                chosen = 0
                for p in Player.query.filter_by(position=pos).order_by(Player.team_id, Player.id):
                    if chosen == n:
                        break
                    if per_club.get(p.team_id, 0) < 3:
                        per_club[p.team_id] = per_club.get(p.team_id, 0) + 1
                        ids.append(p.id)
                        chosen += 1
        return ids

    def config(self):
        html = self.client.get("/squad").get_data(as_text=True)
        return json.loads(re.search(r"window\.SQUAD_CONFIG = (.*?);\n", html, re.S).group(1)), html

    def test_page_serves_real_players_and_deadline(self):
        cfg, html = self.config()
        self.assertEqual(len(cfg["players"]), 6 * 15)
        self.assertEqual(cfg["gameweek"]["number"], 2)
        self.assertNotIn("Mbapp", html)
        p = cfg["players"][0]
        self.assertEqual((p["totalPts"], p["mdPts"], p["name"]), (8, 8, "F. Last1"))
        self.assertRegex(p["fixture"], r"^C\d v C\d$")

    def test_requires_login(self):
        self.client.post("/logout")
        self.assertEqual(self.client.post("/api/squad", json={"player_ids": [1]}).status_code, 302)

    def test_valid_save_and_resave(self):
        ids = self.valid_ids()
        r = self.client.post("/api/squad", json={"player_ids": ids})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["gameweek"], 2)
        with self.app.app_context():
            squad = Squad.query.one()
            self.assertEqual(len(squad.players), SQUAD_SIZE)
            self.assertEqual(sum(sp.is_starter for sp in squad.players), 11)
        self.assertEqual(self.client.post("/api/squad", json={"player_ids": ids}).status_code, 200)  # replace, not duplicate
        with self.app.app_context():
            self.assertEqual(Squad.query.count(), 1)
            self.assertEqual(SquadPlayer.query.count(), SQUAD_SIZE)
        cfg, _ = self.config()
        self.assertEqual(sorted(cfg["initialSquad"]), sorted(ids))        # reloads with the saved squad
        self.assertEqual(max(p["selected"] for p in cfg["players"]), 100)  # the only manager picked them

    def test_rejections(self):
        ids = self.valid_ids()
        for bad in (ids[:14], [ids[0]] * 15, "nonsense", [1.5] * 15, ids[:14] + [99999]):
            r = self.client.post("/api/squad", json={"player_ids": bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertTrue(r.get_json()["errors"])
        with self.app.app_context():
            self.assertEqual(Squad.query.count(), 0)

    def test_server_uses_its_own_prices(self):
        ids = self.valid_ids()
        with self.app.app_context():
            for p in Player.query.all():
                p.price = 9.0
            db.session.commit()
        r = self.client.post("/api/squad", json={"player_ids": ids, "prices": [1] * 15})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(r.get_json()["errors"]), 1)
        self.assertIn("budget", r.get_json()["errors"][0])

    def test_no_open_gameweek(self):
        with self.app.app_context():
            for g in Gameweek.query.all():
                g.deadline = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
            db.session.commit()
        self.assertEqual(self.client.post("/api/squad", json={"player_ids": self.valid_ids()}).status_code, 409)


if __name__ == "__main__":
    unittest.main()
