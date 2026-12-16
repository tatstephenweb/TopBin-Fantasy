"""
Sanity-check the seeded database. Run after seed.py:
    python inspect_db.py
Prints per-league totals, per-team squad makeup, and gameweek coverage, flagging anything odd.
"""
from collections import Counter

from app import create_app
from models import Competition, Fixture, Gameweek, Player, Team

with create_app().app_context():
    for c in Competition.query.order_by(Competition.name):
        teams = Team.query.filter_by(competition_id=c.id).order_by(Team.name).all()
        n = len(teams)
        fx = Fixture.query.filter_by(competition_id=c.id).count()
        expect = n * (n - 1)
        note = "OK" if fx == expect else "<- check (expected if you only seeded some teams)"
        print(f"\n{c.name} {c.season}/{c.season + 1}: {n} teams, {fx} fixtures (a full season of {n} teams has {expect}) {note}")
        for t in teams:
            pos = Counter(p.position for p in t.players)
            total = len(t.players)
            ok = 18 <= total <= 45 and pos["GK"] >= 2 and pos["DEF"] >= 4 and pos["MID"] >= 4 and pos["FWD"] >= 2
            print(f"  {t.name:<30}{total:>3} players  GK{pos['GK']:>2} DEF{pos['DEF']:>2} MID{pos['MID']:>2} FWD{pos['FWD']:>2}{'' if ok else '   <- check'}")

    gws = Gameweek.query.order_by(Gameweek.number).all()
    print(f"\nGameweeks: {len(gws)}")
    if gws:
        print(f"  first: GW{gws[0].number} deadline {gws[0].deadline} | last: GW{gws[-1].number} deadline {gws[-1].deadline}")
    print("Fixtures without a gameweek:", Fixture.query.filter(Fixture.gameweek_id.is_(None)).count())
    print("Players without a team:", Player.query.filter(Player.team_id.is_(None)).count())
    print("Total players:", Player.query.count())
