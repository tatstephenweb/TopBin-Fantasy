"""
Seed the database from Sportmonks: teams, players (current squads), fixtures, gameweeks.

Put SPORTMONKS_TOKEN=... in the .env file first, then:
    python seed.py --league 8 --teams 2      # small test run first (Premier League, 2 teams)
    python seed.py --league 8                # whole Premier League
    python seed.py                           # Premier League + Bundesliga

Every API response is cached in ./cache, so re-running never spends calls twice.
Your plan allows roughly 180 calls an hour; one full league costs about 30-40 calls.
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

import requests

from app import create_app
from config import MISSING_TOKEN_MSG, SPORTMONKS_TOKEN as TOKEN
from models import Competition, Fixture, Gameweek, Player, Team, db

BASE = "https://api.sportmonks.com/v3/football"
CACHE = "cache"

# Sportmonks league ids. 8 and 82 are confirmed on your plan; check the others
# with check_sportmonks.py once you upgrade.
LEAGUES = {8: "Premier League", 82: "Bundesliga", 564: "La Liga", 384: "Serie A", 301: "Ligue 1"}
DEFAULT_LEAGUES = [8, 82]
POS = {24: "GK", 25: "DEF", 26: "MID", 27: "FWD", 1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
START_PRICE = {"GK": 4.5, "DEF": 5.0, "MID": 6.0, "FWD": 7.0}  # placeholder until we price by form


def api(path, refresh=False, **params):
    """GET with a disk cache and automatic paging. Returns the 'data' part.
    refresh=True ignores the cached copy and fetches it again."""
    name = path.strip("/").replace("/", "_") + "_" + "_".join(f"{k}{v}" for k, v in sorted(params.items()))
    fp = os.path.join(CACHE, re.sub(r"[^A-Za-z0-9_.-]", "-", name)[:150] + ".json")
    if os.path.exists(fp) and not refresh:
        with open(fp, encoding="utf-8") as f:
            return json.load(f)
    if not TOKEN:
        sys.exit(MISSING_TOKEN_MSG)
    data, page = None, 1
    while True:
        q = {**params, "api_token": TOKEN}
        if page > 1:
            q["page"] = page
        r = requests.get(f"{BASE}/{path}", params=q, timeout=60)
        if not r.ok:
            sys.exit(f"HTTP {r.status_code} from {path}: {r.text[:400]}")
        body = r.json()
        if "data" not in body:
            msg = str(body.get("message") or body)
            if "no result" in msg.lower():
                data = data or []
                break
            sys.exit(f"Sportmonks says (for {path}): {msg[:400]}")
        chunk = body["data"]
        print(f"  {path} page {page}  (calls left this hour: {(body.get('rate_limit') or {}).get('remaining', '?')})")
        if isinstance(chunk, list):
            data = (data or []) + chunk
            if (body.get("pagination") or {}).get("has_more"):
                page += 1
                continue
        else:
            data = chunk
        break
    os.makedirs(CACHE, exist_ok=True)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return data


def upsert(model, api_id, **vals):
    obj = model.query.filter_by(api_id=api_id).first()
    if not obj:
        obj = model(api_id=api_id)
        db.session.add(obj)
    for k, v in vals.items():
        setattr(obj, k, v)
    return obj


def parse_dt(s):
    return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")  # Sportmonks times are UTC


def seed_league(lid, max_teams=None):
    print(f"\n=== League {lid} ===")
    lg = api(f"leagues/{lid}", include="currentSeason")
    season = lg.get("currentseason") or lg.get("currentSeason")
    if not season:
        sys.exit(f"No current season returned for league {lid}.")
    year = int(str(season["starting_at"])[:4])
    comp = upsert(Competition, lid, name=lg["name"], season=year, season_api_id=season["id"])
    db.session.flush()
    print(f"{lg['name']} season {season.get('name')} (id {season['id']})")

    teams = api(f"teams/seasons/{season['id']}")
    if max_teams:
        teams = teams[:max_teams]
    for t in teams:
        upsert(Team, t["id"], competition_id=comp.id, name=t["name"],
               code=t.get("short_code"), logo=t.get("image_path"))
    db.session.flush()
    print(f"{len(teams)} teams")

    today = date.today().isoformat()
    for t in teams:
        team = Team.query.filter_by(api_id=t["id"]).first()
        for entry in api(f"squads/teams/{t['id']}", include="player") or []:
            if entry.get("end") and str(entry["end"]) < today:
                continue  # contract already ended
            pl = entry.get("player") or {}
            pos = POS.get(entry.get("position_id")) or POS.get(pl.get("position_id"))
            name = pl.get("display_name") or pl.get("common_name") or pl.get("name")
            if not pos or not name:
                continue
            player = Player.query.filter_by(api_id=entry["player_id"]).first()
            if not player:
                player = Player(api_id=entry["player_id"], price=START_PRICE[pos])
                db.session.add(player)
            player.name, player.position, player.team_id = name, pos, team.id
            player.number, player.photo = entry.get("jersey_number"), pl.get("image_path")
    db.session.flush()

    cur, end = date.fromisoformat(str(season["starting_at"])[:10]), date.fromisoformat(str(season["ending_at"])[:10])
    n_fix = 0
    while cur <= end:
        nxt = min(cur + timedelta(days=84), end)
        for f in api(f"fixtures/between/{cur}/{nxt}", filters=f"fixtureLeagues:{lid}",
                     include="participants;scores", per_page=50) or []:
            side = {p["meta"]["location"]: p["id"] for p in f.get("participants") or [] if p.get("meta")}
            home = Team.query.filter_by(api_id=side.get("home")).first()
            away = Team.query.filter_by(api_id=side.get("away")).first()
            if not home or not away:
                continue
            goals = {sc["score"]["participant"]: sc["score"]["goals"]
                     for sc in f.get("scores") or [] if sc.get("description") == "CURRENT"}
            finished = bool(f.get("result_info")) or f.get("state_id") == 5
            upsert(Fixture, f["id"], competition_id=comp.id, home_team_id=home.id, away_team_id=away.id,
                   kickoff=parse_dt(f["starting_at"]),
                   status="FT" if finished else ("NS" if f.get("state_id") == 1 else "OTHER"),
                   home_goals=goals.get("home") if finished else None,
                   away_goals=goals.get("away") if finished else None)
            n_fix += 1
        cur = nxt + timedelta(days=1)
    db.session.commit()
    print(f"{n_fix} fixtures")


def build_gameweeks(year):
    """Group every fixture of the season into Mon-Sun weeks across all leagues."""
    fixtures = (Fixture.query.join(Competition, Fixture.competition_id == Competition.id)
                .filter(Competition.season == year).all())
    if not fixtures:
        return
    week = lambda f: (f.kickoff - timedelta(days=f.kickoff.weekday())).date()
    starts = sorted({week(f) for f in fixtures})
    gws = {}
    for n, s in enumerate(starts, 1):
        gw = Gameweek.query.filter_by(season=year, start_date=s).first() or Gameweek(season=year, start_date=s)
        gw.number = n
        db.session.add(gw)
        gws[s] = gw
    db.session.flush()
    for f in fixtures:
        f.gameweek_id = gws[week(f)].id
    for gw in gws.values():
        gw.deadline = min(f.kickoff for f in fixtures if f.gameweek_id == gw.id)
    db.session.commit()
    print(f"\n{len(gws)} gameweeks built for {year}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", type=int, choices=list(LEAGUES), help="one league id (default: 8 and 82)")
    ap.add_argument("--teams", type=int, help="only the first N teams, for a cheap test run")
    args = ap.parse_args()
    with create_app().app_context():
        for lid in ([args.league] if args.league else DEFAULT_LEAGUES):
            seed_league(lid, args.teams)
        for (yr,) in db.session.query(Competition.season).distinct():
            build_gameweeks(yr)
        print("\nTotals -> teams:", Team.query.count(), "| players:", Player.query.count(),
              "| fixtures:", Fixture.query.count(), "| gameweeks:", Gameweek.query.count())
        print("Sample players:", [(p.name, p.position, p.team.name) for p in Player.query.limit(4)])
        print("Sample fixtures:", [(f.kickoff.strftime("%d %b %H:%M"), f.status, f.home_goals, f.away_goals)
                                   for f in Fixture.query.order_by(Fixture.kickoff).limit(3)])
