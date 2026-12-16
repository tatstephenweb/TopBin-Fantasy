"""
Phase 1 check for Sportmonks: can this plan give us what scoring needs?

With SPORTMONKS_TOKEN set in the .env file:
    python check_sportmonks.py

Optional:
    python check_sportmonks.py --league 501      # use a specific league id from the list it prints
    python check_sportmonks.py --days 60        # how far back to look for a finished match (max ~90)

Uses 3 requests. Your token is never printed.
"""
import argparse
import os
import sys
from collections import Counter
from datetime import date, timedelta

import requests

from config import MISSING_TOKEN_MSG, SPORTMONKS_TOKEN as TOKEN

if not TOKEN:
    sys.exit(MISSING_TOKEN_MSG)
BASE = "https://api.sportmonks.com/v3/football"
print(f"Token length: {len(TOKEN)} characters")


def get(path, **params):
    params["api_token"] = TOKEN
    r = requests.get(f"{BASE}/{path}", params=params, timeout=30)
    if not r.ok:
        sys.exit(f"\nHTTP {r.status_code} from {path}. Server said:\n{r.text[:600]}")
    body = r.json()
    if body.get("message") and "data" not in body:
        sys.exit(f"\nSportmonks says: {body['message']}")
    rl = body.get("rate_limit") or {}
    print(f"\n[{path}] OK | calls left this hour: {rl.get('remaining', '?')}")
    return body


ap = argparse.ArgumentParser()
ap.add_argument("--league", type=int)
ap.add_argument("--days", type=int, default=90)
args = ap.parse_args()

# 1. Which leagues does this plan include?
leagues = get("leagues", per_page=50)["data"]
print("Leagues on your plan:")
for l in leagues:
    print(f"  {l['id']:>5}  {l['name']}")
if not leagues:
    sys.exit("No leagues returned. Check your plan in the Sportmonks dashboard.")
league_id = args.league or leagues[0]["id"]
print(f"Using league {league_id}")

# 2. A finished fixture from the last few weeks
end, start = date.today(), date.today() - timedelta(days=min(args.days, 95))
fixtures = get(f"fixtures/between/{start}/{end}", filters=f"fixtureLeagues:{league_id}",
               include="participants;scores", per_page=50).get("data") or []
finished = [f for f in fixtures if f.get("result_info") or f.get("state_id") == 5]
if not finished:
    sys.exit(f"No finished fixtures for league {league_id} between {start} and {end}. "
             "Try another --league from the list, or a bigger --days.")
fx = finished[-1]
print("Match:", fx.get("name"), "| fixture id", fx["id"], "| date", fx.get("starting_at"))

# 3. Player stats and events for that match
d = get(f"fixtures/{fx['id']}", include="lineups.details.type;events.type;participants")["data"]
lineups = d.get("lineups") or []
print(f"Lineup entries: {len(lineups)}")
if not lineups:
    sys.exit("No lineups returned: player stats are not available on this plan or league.")


def stats_of(entry):
    out = {}
    for det in entry.get("details") or []:
        t = det.get("type") or {}
        name = t.get("developer_name") or t.get("name") or f"type_{det.get('type_id')}"
        out[name] = (det.get("data") or {}).get("value")
    return out


seen = Counter()
rows = []
for e in lineups:
    s = stats_of(e)
    seen.update(s.keys())
    rows.append((e.get("player_name"), e.get("type_id"), s))

print("\nStat names available per player (and how many players have each):")
for name, n in seen.most_common():
    print(f"  {name:<35} {n}")

print("\nFirst 5 starters:")
for name, tid, s in [r for r in rows if r[1] == 11][:5]:
    keys = ["MINUTES_PLAYED", "GOALS", "ASSISTS", "YELLOWCARDS", "REDCARDS", "GOALKEEPER_CLEANSHEET"]
    print(f"  {name}: " + ", ".join(f"{k}={s.get(k)}" for k in keys))

ev = Counter(((e.get("type") or {}).get("developer_name") or (e.get("type") or {}).get("name") or "?")
             for e in d.get("events") or [])
print("\nMatch events:", dict(ev))
print("\nDone. Send me everything above this line.")
