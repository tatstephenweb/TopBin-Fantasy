"""
Fantasy scoring rules in one place, so they are easy to read and tune.
Pure functions only: no database, no API. Everything here is covered by test_scoring.py.
"""

GOAL_POINTS = {"GK": 6, "DEF": 6, "MID": 5, "FWD": 4}
CLEAN_SHEET_POINTS = {"GK": 4, "DEF": 4, "MID": 0, "FWD": 0}
ASSIST_POINTS = 3
PLAYED_60_POINTS = 2        # 60+ minutes on the pitch
PLAYED_UNDER_60_POINTS = 0  # set to 1 for the common "any appearance" point
YELLOW_POINTS = -1
RED_POINTS = -3             # a sending-off (including a second yellow) is -3 in total
OWN_GOAL_POINTS = -2
PENALTY_MISS_POINTS = -2
CLEAN_SHEET_MINUTES = 60


def is_clean_sheet(position, minutes, conceded):
    """Goalkeepers and defenders get a clean sheet for 60+ minutes with no goals conceded while on the pitch."""
    return CLEAN_SHEET_POINTS.get(position, 0) > 0 and minutes >= CLEAN_SHEET_MINUTES and conceded == 0


def score_player(position, minutes, goals=0, assists=0, conceded=0,
                 yellows=0, reds=0, own_goals=0, pens_missed=0):
    """
    Points for one player in one match.
    Returns (total, breakdown, clean_sheet) where breakdown is a list of (label, points)
    for every line that is not zero, ready to show in the player pop-up.
    """
    if minutes <= 0:
        return 0, [], False

    lines = []

    def add(label, pts):
        if pts:
            lines.append((label, pts))

    add(f"Played {minutes} minutes", PLAYED_60_POINTS if minutes >= 60 else PLAYED_UNDER_60_POINTS)
    if goals:
        add(f"{goals} {'goal' if goals == 1 else 'goals'}", goals * GOAL_POINTS[position])
    if assists:
        add(f"{assists} {'assist' if assists == 1 else 'assists'}", assists * ASSIST_POINTS)
    clean = is_clean_sheet(position, minutes, conceded)
    if clean:
        add("Clean sheet", CLEAN_SHEET_POINTS[position])
    if reds:
        add("Red card", reds * RED_POINTS)  # a sending-off replaces any yellow cards
    elif yellows:
        add(f"{yellows} yellow {'card' if yellows == 1 else 'cards'}", yellows * YELLOW_POINTS)
    if own_goals:
        add("Own goal", own_goals * OWN_GOAL_POINTS)
    if pens_missed:
        add("Missed penalty", pens_missed * PENALTY_MISS_POINTS)

    return sum(p for _, p in lines), lines, clean
