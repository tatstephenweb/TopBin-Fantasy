"""
Phase 1, second check: do assists, red cards, own goals and penalties show up?

With SPORTMONKS_TOKEN set in the .env file:
    python check_events.py                  # Premier League, last 8 finished matches
    python check_events.py --league 82      # Bundesliga
    python check_events.py --matches 12     # scan more matches (1 request each)

Uses about 2 + one request per match. Your token is never printed.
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


def get(path, **params):
    params["api_token"] = TOKEN
    r = requests.get(f"{BASE}/{path}", params=params, timeout=30)
    if not r.ok:
        sys.exit(f"HTTP {r.status_code} from {path}: {r.text[:400]}")
    body = r.json()
    print(f"[{path}] OK | calls left this hour: {(body.get('rate_limit') or {}).get('remaining', '?')}")
    return body


ap = argparse.ArgumentParser()
ap.add_argument("--league", type=int, default=8)
ap.add_argument("--matches", type=int, default=8)
args = ap.parse_args()

end, start = date.today(), date.today() - timedelta(days=45)
fixtures = get(f"fixtures/between/{start}/{end}", filters=f"fixtureLeagues:{args.league}",
               include="scores", per_page=50).get("data") or []
finished = [f for f in fixtures if f.get("result_info") or f.get("state_id") == 5]
finished = finished[-args.matches:]
if not finished:
    sys.exit("No finished matches found for that league in the last 45 days.")

KEYWORDS = ("GOAL", "ASSIST", "RED", "YELLOW", "PEN", "CLEAN", "SAVE")
stat_names, event_types, goal_samples, red_samples = Counter(), Counter(), [], []

for f in finished:
    d = get(f"fixtures/{f['id']}", include="lineups.details.type;events.type")["data"]
    for e in d.get("lineups") or []:
        for det in e.get("details") or []:
            t = det.get("type") or {}
            name = t.get("developer_name") or t.get("name") or f"type_{det.get('type_id')}"
            if any(k in name.upper() for k in KEYWORDS):
                stat_names[name] += 1
    for ev in d.get("events") or []:
        t = ev.get("type") or {}
        name = t.get("developer_name") or t.get("name") or f"type_{ev.get('type_id')}"
        event_types[name] += 1
        row = {k: ev.get(k) for k in ("minute", "player_name", "related_player_name", "info", "addition", "result")}
        if name == "GOAL" and len(goal_samples) < 4:
            goal_samples.append(row)
        if "RED" in name.upper() and "YELLOW" not in name.upper() and len(red_samples) < 2:
            red_samples.append((name, row))

print(f"\nScanned {len(finished)} matches.")
print("\nPlayer stat names (relevant ones) and how many player rows have them:")
for k, v in sorted(stat_names.items()):
    print(f"  {k:<30} {v}")
print("\nMatch event types seen:")
for k, v in event_types.most_common():
    print(f"  {k:<30} {v}")
print("\nSample GOAL events (is the assist in related_player_name?):")
for g in goal_samples:
    print(" ", g)
print("\nSample red card events:", red_samples or "none in these matches")
print("\nDone. Send me everything above this line.")
