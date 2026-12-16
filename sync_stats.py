"""
Pull player match stats for finished fixtures and turn them into fantasy points.

    python sync_stats.py --league 8 --limit 30     # next 30 finished Premier League matches not yet synced
    python sync_stats.py                           # next 100 finished matches, any league
    python sync_stats.py --gameweek 5 --refresh    # fetch gameweek 5 again (stat corrections) and re-score it

Costs one API call per match; responses are cached. Progress is saved after every match,
so if you hit the hourly limit just run it again later and it carries on.
"""
import argparse
from collections import Counter, defaultdict

from sqlalchemy import func

from app import create_app
from models import Competition, Fixture, Gameweek, Player, PlayerStat, Team, db
from scoring import score_player
from seed import api

INCLUDE = "lineups.details.type;events.type"


def _name(obj):
    t = (obj or {}).get("type") or {}
    return (t.get("developer_name") or t.get("name") or "").upper()


def stat_values(entry):
    """{STAT_NAME: number} for one lineup entry. Non-numeric stats are ignored."""
    out = {}
    for d in entry.get("details") or []:
        name, val = _name(d), (d.get("data") or {}).get("value")
        if name and isinstance(val, (int, float)) and not isinstance(val, bool):
            out[name] = val
    return out


def stat_like(stats, *tokens):
    """Sum of every stat whose name contains all the tokens (handles slightly different spellings)."""
    return sum(v for k, v in stats.items() if all(t in k for t in tokens))


def event_counts(events):
    """Per-player counts of cards, own goals and missed penalties, read from the match events."""
    ev = defaultdict(Counter)
    for e in events or []:
        pid, name = e.get("player_id"), _name(e)
        if not pid or not name:
            continue
        if name == "YELLOWCARD":
            ev[pid]["yellow"] += 1
        elif name in ("REDCARD", "YELLOWREDCARD"):
            ev[pid]["red"] += 1
        elif "OWN" in name and "GOAL" in name:
            ev[pid]["own"] += 1
        elif "MISS" in name and "PEN" in name:
            ev[pid]["pen_miss"] += 1
    return ev


def build_stat_rows(detail, home_goals, away_goals, home_api, away_api, players):
    """
    detail  : the fixture response from Sportmonks (with lineups and events)
    players : {sportmonks_player_id: Player}
    Returns (rows, report). rows are dicts ready for PlayerStat; report holds data-quality counters.
    """
    ev = event_counts(detail.get("events"))
    rows, report = [], Counter()
    for entry in detail.get("lineups") or []:
        pid = entry.get("player_id")
        stats = stat_values(entry)
        minutes = int(stats.get("MINUTES_PLAYED", 0))
        if minutes <= 0:
            continue
        player = players.get(pid)
        if not player:
            report["unknown_players"] += 1
            continue

        goals = int(stats.get("GOALS", 0))
        assists = int(stats.get("ASSISTS", 0))
        conceded = int(max(stats.get("GOALS_CONCEDED", 0), stats.get("GOALKEEPER_GOALS_CONCEDED", 0)))
        yellows = int(max(stats.get("YELLOWCARDS", 0), ev[pid]["yellow"]))
        reds = int(max(stats.get("REDCARDS", 0) + stats.get("YELLOWRED_CARDS", 0), ev[pid]["red"]))
        own = int(max(stat_like(stats, "OWN", "GOAL"), ev[pid]["own"]))
        pens = int(max(stat_like(stats, "PEN", "MISS"), ev[pid]["pen_miss"]))

        points, breakdown, clean = score_player(player.position, minutes, goals, assists, conceded,
                                                yellows, reds, own, pens)
        rows.append(dict(player_id=player.id, name=player.name, position=player.position, minutes=minutes,
                         goals=goals, assists=assists, clean_sheet=clean, yellows=yellows, reds=reds,
                         own_goals=own, pens_missed=pens, points=points))

        # sanity check: a full-match defender/keeper should have conceded exactly what the other team scored
        if player.position in ("GK", "DEF") and minutes >= 90:
            expected = away_goals if entry.get("team_id") == home_api else home_goals
            report["cs_checked"] += 1
            if conceded != expected:
                report["cs_mismatch"] += 1

    scored = sum(r["goals"] + r["own_goals"] for r in rows)
    report["goals_ok"] = int(scored == (home_goals or 0) + (away_goals or 0))
    return rows, report


def run(league=None, gameweek=None, limit=100, refresh=False):
    players = {p.api_id: p for p in Player.query.all()}
    team_api = {t.id: t.api_id for t in Team.query.all()}
    team_name = {t.id: t.name for t in Team.query.all()}
    gw_number = {g.id: g.number for g in Gameweek.query.all()}

    q = Fixture.query.filter_by(status="FT")
    if league:
        q = q.join(Competition, Fixture.competition_id == Competition.id).filter(Competition.api_id == league)
    if gameweek:
        q = q.join(Gameweek, Fixture.gameweek_id == Gameweek.id).filter(Gameweek.number == gameweek)
    if not refresh:
        q = q.filter(~Fixture.id.in_(db.session.query(PlayerStat.fixture_id)))
    todo = q.order_by(Fixture.kickoff).limit(limit).all()
    print(f"{len(todo)} matches to sync")

    totals, bad_goals = Counter(), []
    for f in todo:
        detail = api(f"fixtures/{f.api_id}", refresh=refresh, include=INCLUDE) or {}
        label = (f"GW{gw_number.get(f.gameweek_id, '?')} {team_name[f.home_team_id]} "
                 f"{f.home_goals}-{f.away_goals} {team_name[f.away_team_id]}")
        if not detail.get("lineups"):
            print(f"  {label}: no lineup data returned, skipped")
            totals["no_data"] += 1
            continue
        rows, rep = build_stat_rows(detail, f.home_goals, f.away_goals,
                                    team_api[f.home_team_id], team_api[f.away_team_id], players)
        PlayerStat.query.filter_by(fixture_id=f.id).delete()
        for r in rows:
            db.session.add(PlayerStat(fixture_id=f.id, **{k: v for k, v in r.items() if k not in ("name", "position")}))
        db.session.commit()  # saved after every match, so a rate-limit stop loses nothing
        totals.update(rep)
        totals["synced"] += 1
        if not rep["goals_ok"]:
            bad_goals.append(label)
        print(f"  {label}: {len(rows)} players, goals check {'OK' if rep['goals_ok'] else 'MISMATCH'}")

    print(f"\nSynced {totals['synced']} matches ({totals['no_data']} without lineup data).")
    print(f"Goal totals matching the final score: {totals['synced'] - len(bad_goals)} of {totals['synced']}")
    for b in bad_goals[:10]:
        print("   mismatch:", b)
    if totals["cs_checked"]:
        print(f"Clean-sheet check: {totals['cs_checked'] - totals['cs_mismatch']} of {totals['cs_checked']} "
              f"full-match defenders/keepers agree with the final score")
    if totals["unknown_players"]:
        print(f"Players not in our database (moved clubs etc.), skipped: {totals['unknown_players']}")

    top = (db.session.query(Player.name, Player.position, func.sum(PlayerStat.points).label("pts"))
           .join(PlayerStat, PlayerStat.player_id == Player.id).group_by(Player.id)
           .order_by(func.sum(PlayerStat.points).desc()).limit(8).all())
    print("\nTop players by points so far:")
    for n, pos, pts in top:
        print(f"  {n:<28}{pos:<5}{pts}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", type=int, help="Sportmonks league id, e.g. 8 or 82")
    ap.add_argument("--gameweek", type=int)
    ap.add_argument("--limit", type=int, default=100, help="max matches (= API calls) this run")
    ap.add_argument("--refresh", action="store_true", help="fetch again and re-score, ignoring cache")
    a = ap.parse_args()
    with create_app().app_context():
        run(a.league, a.gameweek, a.limit, a.refresh)
