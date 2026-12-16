"""
The squad picker: serves real players to the squad page and saves a user's 15-player squad.
The browser also checks the rules, but only the checks in this file count.
"""
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import func

from models import Fixture, Gameweek, Player, PlayerStat, Squad, SquadPlayer, Team, Competition, db

SQUAD_SIZE = 15
COMPOSITION = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
POS_LABEL = {"GK": "goalkeepers", "DEF": "defenders", "MID": "midfielders", "FWD": "forwards"}
BUDGET = 100.0
MAX_PER_CLUB = 3
DEFAULT_LINEUP = {"GK": 1, "DEF": 4, "MID": 4, "FWD": 2}  # 4-4-2 until the user picks their own

bp = Blueprint("squads", __name__)


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- rules ----------

def clean_ids(raw):
    """A list of ints, or None if the input is not one."""
    if not isinstance(raw, list) or any(isinstance(i, bool) or not isinstance(i, int) for i in raw):
        return None
    return raw


def validate_squad(ids, by_id, team_name):
    """Return a list of problems (empty list = valid). by_id maps player id -> Player."""
    if len(ids) != SQUAD_SIZE:
        return [f"Pick exactly {SQUAD_SIZE} players (you have {len(ids)})."]
    if len(set(ids)) != len(ids):
        return ["The same player is picked twice."]
    if any(i not in by_id for i in ids):
        return ["One or more of those players don't exist."]

    errors, chosen = [], [by_id[i] for i in ids]
    counts = Counter(p.position for p in chosen)
    for pos, need in COMPOSITION.items():
        if counts[pos] != need:
            errors.append(f"You need {need} {POS_LABEL[pos]} (you have {counts[pos]}).")
    cost = round(sum(p.price for p in chosen), 1)
    if cost > BUDGET + 1e-9:
        errors.append(f"Your squad costs {cost:g}m, over the {BUDGET:g}m budget.")
    for team_id, n in Counter(p.team_id for p in chosen).items():
        if n > MAX_PER_CLUB:
            errors.append(f"Max {MAX_PER_CLUB} players from one club ({n} from {team_name.get(team_id, 'one club')}).")
    return errors


def default_lineup(players):
    """Ids of the 11 starters: the priciest players in a 4-4-2. Everyone else is on the bench."""
    starters = set()
    for pos, n in DEFAULT_LINEUP.items():
        pool = sorted((p for p in players if p.position == pos), key=lambda p: -p.price)
        starters.update(p.id for p in pool[:n])
    return starters


# ---------- gameweeks and saved squads ----------

def editable_gameweek(now):
    """The next gameweek whose deadline has not passed yet."""
    return Gameweek.query.filter(Gameweek.deadline > now).order_by(Gameweek.start_date).first()


def saved_squad_ids(user_id, gw):
    """The user's squad for this gameweek, or the latest earlier one (squads carry forward)."""
    if not gw:
        return []
    squad = (Squad.query.join(Gameweek, Squad.gameweek_id == Gameweek.id)
             .filter(Squad.user_id == user_id, Gameweek.start_date <= gw.start_date)
             .order_by(Gameweek.start_date.desc()).first())
    return [sp.player_id for sp in squad.players] if squad else []


# ---------- what the page needs ----------

def club_codes(teams):
    """A short unique code for every club, e.g. ARS, MCI."""
    seen, out = set(), {}
    for t in sorted(teams, key=lambda t: t.name):
        base = ((t.code or re.sub(r"[^A-Za-z]", "", t.name)[:3]) or "CLB").upper()
        code, n = base, 2
        while code in seen:
            code, n = f"{base}{n}", n + 1
        seen.add(code)
        out[t.id] = code
    return out


def short_name(full):
    parts = (full or "").split()
    return full if len(parts) < 2 else f"{parts[0][0]}. {' '.join(parts[1:])}"


def build_players(now, gw):
    teams = Team.query.all()
    comps = {c.id: c.name for c in Competition.query.all()}
    code = club_codes(teams)
    team = {t.id: t for t in teams}

    # next fixture per club, as "ARS v CHE"
    nxt = {}
    for f in Fixture.query.filter(Fixture.kickoff > now).order_by(Fixture.kickoff):
        label = f"{code[f.home_team_id]} v {code[f.away_team_id]}"
        nxt.setdefault(f.home_team_id, label)
        nxt.setdefault(f.away_team_id, label)

    # points: season total, last 5 matches (form), and the latest gameweek that has stats
    history = defaultdict(list)
    for pid, pts in (db.session.query(PlayerStat.player_id, PlayerStat.points)
                     .join(Fixture, PlayerStat.fixture_id == Fixture.id).order_by(Fixture.kickoff)):
        history[pid].append(pts)
    latest = (db.session.query(func.max(Gameweek.number)).join(Fixture, Fixture.gameweek_id == Gameweek.id)
              .join(PlayerStat, PlayerStat.fixture_id == Fixture.id).scalar())
    last_gw = {}
    if latest:
        last_gw = dict(db.session.query(PlayerStat.player_id, func.sum(PlayerStat.points))
                       .join(Fixture, PlayerStat.fixture_id == Fixture.id)
                       .join(Gameweek, Fixture.gameweek_id == Gameweek.id)
                       .filter(Gameweek.number == latest).group_by(PlayerStat.player_id))

    # how many managers picked each player (for the "selected %" column)
    picked, total_squads = Counter(), 0
    if gw:
        total_squads = Squad.query.filter_by(gameweek_id=gw.id).count()
        picked.update(dict(db.session.query(SquadPlayer.player_id, func.count(SquadPlayer.id))
                           .join(Squad, SquadPlayer.squad_id == Squad.id)
                           .filter(Squad.gameweek_id == gw.id).group_by(SquadPlayer.player_id)))

    out = []
    for p in Player.query.filter(Player.team_id.isnot(None)).all():
        t, pts = team[p.team_id], history.get(p.id, [])
        total = sum(pts)
        recent = pts[-5:]
        hue = (t.api_id * 47) % 360
        out.append({
            "id": p.id, "name": short_name(p.name), "fullName": p.name, "pos": p.position,
            "team": code[p.team_id], "teamName": t.name, "league": comps.get(t.competition_id, ""),
            "fixture": nxt.get(p.team_id, "No fixture"), "price": p.price, "totalPts": total,
            "selected": round(100 * picked[p.id] / total_squads) if total_squads else 0,
            "mdPts": last_gw.get(p.id, 0), "ptsPerEuro": round(total / p.price, 1) if p.price else 0,
            "form": f"{sum(recent) / len(recent):.1f}" if recent else "0.0", "badgeType": "info",
            "jerseyColor": f"hsl({hue}, 65%, 45%)", "trimColor": "#ffffff",
            "initials": "".join(w[0] for w in p.name.split()[:2]).upper(),
        })
    return out


# ---------- routes ----------

@bp.route("/squad")
@login_required
def squad_page():
    now = utcnow()
    gw = editable_gameweek(now)
    config = {
        "players": build_players(now, gw),
        "initialSquad": saved_squad_ids(current_user.id, gw),
        "budget": BUDGET, "maxPerClub": MAX_PER_CLUB,
        "gameweek": {"number": gw.number, "deadline": gw.deadline.isoformat()} if gw else None,
    }
    return render_template("squad.html", config=config)


@bp.route("/api/squad", methods=["POST"])
@login_required
def save_squad():
    gw = editable_gameweek(utcnow())
    if not gw:
        return jsonify(errors=["There is no open gameweek right now."]), 409
    ids = clean_ids((request.get_json(silent=True) or {}).get("player_ids"))
    if ids is None:
        return jsonify(errors=["Invalid squad data."]), 400

    by_id = {p.id: p for p in Player.query.filter(Player.id.in_(ids))}
    team_name = {t.id: t.name for t in Team.query.all()}
    errors = validate_squad(ids, by_id, team_name)
    if errors:
        return jsonify(errors=errors), 400

    old = Squad.query.filter_by(user_id=current_user.id, gameweek_id=gw.id).first()
    if old:
        db.session.delete(old)
        db.session.flush()
    starters = default_lineup(list(by_id.values()))
    squad = Squad(user_id=current_user.id, gameweek_id=gw.id)
    squad.players = [SquadPlayer(player_id=i, is_starter=i in starters) for i in ids]
    db.session.add(squad)
    db.session.commit()
    return jsonify(ok=True, gameweek=gw.number, deadline=gw.deadline.isoformat(),
                   cost=round(sum(by_id[i].price for i in ids), 1))
