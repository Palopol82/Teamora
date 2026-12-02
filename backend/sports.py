"""Sport presets (port of Sports.cs, version 0913) + the stat sheets.

Positions: x/y = spot on the FULL surface (own team on the left, attacking right, 0..1).
           hx/hy = spot in the attacking-HALF picture (hx 0 = halfway line .. 1 = end line/goal, hy 0 = left .. 1 = right).

Stat sheets
-----------
* "skater" sheet: the columns for every player (basketball/volleyball: for everybody).
* "goalie" sheet: a SEPARATE sheet for goalkeepers (football, floorball, ice hockey). A player uses the goalie
  sheet when his MAIN position is one of `goalie_positions`.
* `derived` columns are never typed in - they are computed from the other columns (and recomputed on the server
  whenever stats are saved):
      {"col": "PTS", "op": "sum", "of": ["Goals", "Assists"]}     PTS = Goals + Assists
      {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}          SV% = Saves / SA * 100
  Totals over many games: "sum" columns add up, "pct" columns are recomputed from the summed columns.
* Events (live match / video tags) add amounts to BASE columns only; derived columns follow automatically.
"""

# (code, name, x, y, hx, hy)
FOOTBALL_POS = [
    ("GK", "Goalkeeper", .06, .50, .08, .50), ("LB", "Left Back", .20, .12, .30, .10),
    ("LCB", "Left Center Back", .20, .37, .20, .38), ("CB", "Center Back", .18, .50, .20, .50),
    ("RCB", "Right Center Back", .20, .63, .20, .62), ("RB", "Right Back", .20, .88, .30, .90),
    ("CDM", "Defensive Midfielder", .34, .50, .45, .50), ("LM", "Left Midfielder", .45, .12, .62, .08),
    ("LCM", "Left Central Midfielder", .42, .33, .55, .32), ("CM", "Central Midfielder", .44, .50, .55, .50),
    ("RCM", "Right Central Midfielder", .42, .67, .55, .68), ("RM", "Right Midfielder", .45, .88, .62, .92),
    ("CAM", "Attacking Midfielder", .52, .50, .70, .50), ("LW", "Left Winger", .58, .14, .78, .18),
    ("RW", "Right Winger", .58, .86, .78, .82), ("ST", "Striker", .64, .50, .84, .50),
]

SPORTS = {
    "Basketball": {
        "label": "Basketball",
        "starters": 5,
        "positions": [
            ("PG", "Point Guard", .60, .50, .28, .50), ("SG", "Shooting Guard", .70, .80, .42, .83),
            ("SF", "Small Forward", .70, .20, .42, .17), ("PF", "Power Forward", .80, .66, .58, .66),
            ("C", "Center", .86, .40, .82, .38),
        ],
        "lineup": ["PG", "SG", "SF", "PF", "C"],
        "units": [],
        "goalie_positions": [],
        "sheets": {"skater": {"stats": ["PTS", "REB", "AST", "STL", "BLK", "TO", "MIN"], "derived": []}},
        "events": [
            {"code": "2pt", "label": "+2 points", "skater": {"PTS": 2}},
            {"code": "3pt", "label": "+3 points", "skater": {"PTS": 3}},
            {"code": "ft", "label": "Free throw", "skater": {"PTS": 1}},
            {"code": "reb", "label": "Rebound", "skater": {"REB": 1}},
            {"code": "ast", "label": "Assist", "skater": {"AST": 1}},
            {"code": "stl", "label": "Steal", "skater": {"STL": 1}},
            {"code": "blk", "label": "Block", "skater": {"BLK": 1}},
            {"code": "to", "label": "Turnover", "skater": {"TO": 1}},
        ],
        "views": [
            {"name": "Full court", "asset": "basketball_full.png", "kind": "Full", "rect": [.0817, .125, .835, .7525]},
            {"name": "Half court", "asset": "basketball_half.png", "kind": "Half", "halfRect": [.1404, .125, .7163, .7525]},
        ],
    },
    "Volleyball": {
        "label": "Volleyball",
        "starters": 6,
        "positions": [
            ("S", "Setter", .42, .80, .42, .80), ("OH1", "Outside Hitter (front)", .42, .20, .42, .20),
            ("MB1", "Middle Blocker (front)", .42, .50, .42, .50), ("OPP", "Opposite", .14, .80, .14, .80),
            ("OH2", "Outside Hitter (back)", .14, .20, .14, .20), ("MB2", "Middle Blocker (back)", .17, .50, .17, .50),
            ("L", "Libero", .06, .50, .06, .50),
        ],
        "lineup": ["S", "OH1", "MB1", "OPP", "OH2", "L"],
        "units": [],
        "goalie_positions": [],
        "sheets": {"skater": {"stats": ["PTS", "Kills", "Aces", "Blocks", "Digs", "Assists"], "derived": []}},
        "events": [
            {"code": "kill", "label": "Kill", "skater": {"Kills": 1, "PTS": 1}},
            {"code": "ace", "label": "Ace", "skater": {"Aces": 1, "PTS": 1}},
            {"code": "blk", "label": "Block", "skater": {"Blocks": 1, "PTS": 1}},
            {"code": "dig", "label": "Dig", "skater": {"Digs": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}},
        ],
        "views": [{"name": "Court", "asset": "volleyball.png", "kind": "Full", "rect": [.0437, .178, .910, .7415]}],
    },
    "Floorball": {
        "label": "Floorball",
        "starters": 6,
        "positions": [
            ("G", "Goalie", .04, .50, .03, .50), ("LD", "Left Defender", .25, .30, .28, .30),
            ("RD", "Right Defender", .25, .70, .28, .70), ("C", "Center", .50, .50, .60, .50),
            ("LW", "Left Wing", .62, .15, .70, .15), ("RW", "Right Wing", .62, .85, .70, .85),
        ],
        "lineup": ["G", "LD", "RD", "C", "LW", "RW"],
        "units": ["Line 1", "Line 2", "Line 3", "Line 4", "Goalies", "Power play", "Penalty kill"],
        "goalie_positions": ["G"],
        "sheets": {
            "skater": {"stats": ["Goals", "Assists", "PTS", "+/-", "PIM", "Shots"],
                       "derived": [{"col": "PTS", "op": "sum", "of": ["Goals", "Assists"]}]},
            "goalie": {"stats": ["Saves", "GA", "SA", "SV%"],
                       "derived": [{"col": "SA", "op": "sum", "of": ["Saves", "GA"]},
                                   {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}]},
        },
        "events": [
            {"code": "goal", "label": "Goal", "skater": {"Goals": 1, "Shots": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}},
            {"code": "shot", "label": "Shot", "skater": {"Shots": 1}},
            {"code": "pen", "label": "2-min penalty", "skater": {"PIM": 2}},
            {"code": "save", "label": "Goalie save", "goalie": {"Saves": 1}},
            {"code": "ga", "label": "Goal against", "goalie": {"GA": 1}},
        ],
        "views": [
            {"name": "Full court", "asset": "floorball_full.png", "kind": "Full", "rect": [.0455, .0833, .9091, .8333]},
            {"name": "Offensive half", "asset": "floorball_half.png", "kind": "Half", "halfRect": [.0833, .0833, .8333, .8333]},
        ],
    },
    "IceHockey": {
        "label": "Ice hockey",
        "starters": 6,
        "positions": [
            ("G", "Goalie", .05, .50, .03, .50), ("LD", "Left Defense", .22, .30, .30, .28),
            ("RD", "Right Defense", .22, .70, .30, .72), ("C", "Center", .50, .50, .62, .50),
            ("LW", "Left Wing", .58, .15, .70, .15), ("RW", "Right Wing", .58, .85, .70, .85),
        ],
        "lineup": ["G", "LD", "RD", "C", "LW", "RW"],
        "units": ["Forwards 1", "Forwards 2", "Forwards 3", "Forwards 4", "Defence 1", "Defence 2", "Defence 3",
                  "Goalies", "Power play 1", "Power play 2", "Penalty kill 1", "Penalty kill 2"],
        "goalie_positions": ["G"],
        "sheets": {
            "skater": {"stats": ["Goals", "Assists", "PTS", "+/-", "PIM", "Shots", "Hits"],
                       "derived": [{"col": "PTS", "op": "sum", "of": ["Goals", "Assists"]}]},
            "goalie": {"stats": ["Saves", "GA", "SA", "SV%"],
                       "derived": [{"col": "SA", "op": "sum", "of": ["Saves", "GA"]},
                                   {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}]},
        },
        "events": [
            {"code": "goal", "label": "Goal", "skater": {"Goals": 1, "Shots": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}},
            {"code": "shot", "label": "Shot", "skater": {"Shots": 1}},
            {"code": "pen", "label": "2-min penalty", "skater": {"PIM": 2}},
            {"code": "hit", "label": "Hit", "skater": {"Hits": 1}},
            {"code": "save", "label": "Goalie save", "goalie": {"Saves": 1}},
            {"code": "ga", "label": "Goal against", "goalie": {"GA": 1}},
        ],
        "views": [
            {"name": "Full rink", "asset": "hockey_full.png", "kind": "Full", "rect": [.0435, .08, .9130, .84]},
            {"name": "Offensive zone", "asset": "hockey_half.png", "kind": "Half", "halfRect": [.08, .08, .84, .84]},
        ],
    },
    "Football": {
        "label": "Football",
        "starters": 11,
        "positions": FOOTBALL_POS,
        "lineup": ["GK", "LB", "LCB", "RCB", "RB", "CDM", "LCM", "RCM", "LW", "ST", "RW"],
        "units": [],
        "goalie_positions": ["GK"],
        "sheets": {
            "skater": {"stats": ["Goals", "Assists", "Shots", "Yellow", "Red", "Minutes"], "derived": []},
            "goalie": {"stats": ["Saves", "GA", "SA", "SV%", "Yellow", "Red", "Minutes"],
                       "derived": [{"col": "SA", "op": "sum", "of": ["Saves", "GA"]},
                                   {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}]},
        },
        "events": [
            {"code": "goal", "label": "Goal", "skater": {"Goals": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}},
            {"code": "shot", "label": "Shot", "skater": {"Shots": 1}},
            {"code": "yel", "label": "Yellow card", "skater": {"Yellow": 1}, "goalie": {"Yellow": 1}},
            {"code": "red", "label": "Red card", "skater": {"Red": 1}, "goalie": {"Red": 1}},
            {"code": "save", "label": "Goalie save", "goalie": {"Saves": 1}},
            {"code": "ga", "label": "Goal against", "goalie": {"GA": 1}},
        ],
        "views": [
            {"name": "Full pitch", "asset": "football_full.png", "kind": "Full", "rect": [.0625, .0897, .873, .8179]},
            {"name": "Half pitch / corners", "asset": "football_half.png", "kind": "Half",
             "halfRect": [.0897, .1221, .8179, .8550], "portrait": True, "defendersInBox": True},
        ],
    },
}

DEFAULT_SPORT = "Football"


def sport_of(name: str) -> dict:
    return SPORTS.get(name) or SPORTS[DEFAULT_SPORT]


def is_goalie(sport: dict, position: str) -> bool:
    return position in sport["goalie_positions"]


def sheet_kind(sport: dict, position: str) -> str:
    return "goalie" if is_goalie(sport, position) else "skater"


def sheet_for(sport: dict, kind: str) -> dict:
    return sport["sheets"].get(kind) or sport["sheets"]["skater"]


def derive(sheet: dict, values) -> list:
    """Exactly len(stats) numbers: base columns as given (extra cut, missing 0); derived columns computed."""
    cols = sheet["stats"]
    v = []
    for i in range(len(cols)):
        try:
            v.append(float(values[i]) if i < len(values) else 0.0)
        except (TypeError, ValueError):
            v.append(0.0)
    for d in sheet["derived"]:
        i = cols.index(d["col"])
        a = [v[cols.index(c)] for c in d["of"]]
        if d["op"] == "sum":
            v[i] = sum(a)
        elif d["op"] == "pct":
            v[i] = round(a[0] / a[1] * 100, 1) if a[1] else 0.0
    return v


def base_columns(sheet: dict) -> set:
    return {c for c in sheet["stats"]} - {d["col"] for d in sheet["derived"]}


def apply_event(sheet: dict, values: list, add: dict) -> list:
    """Add an event's amounts (by column name) to a values list (derived columns are recomputed by the caller)."""
    out = list(values)
    for col, amount in add.items():
        if col in sheet["stats"]:
            out[sheet["stats"].index(col)] += amount
    return out


def sport_info(sport: str) -> dict:
    """JSON description of a sport for the browser (the browser translates every English name itself)."""
    key = sport if sport in SPORTS else DEFAULT_SPORT
    s = SPORTS[key]
    return {
        "type": key,
        "name": s["label"],
        "starters": s["starters"],
        "positions": [{"code": c, "name": n, "x": x, "y": y, "hx": hx, "hy": hy} for c, n, x, y, hx, hy in s["positions"]],
        "lineup": s["lineup"],
        "units": s["units"],
        "goaliePositions": s["goalie_positions"],
        "sheets": s["sheets"],
        "events": [{"code": e["code"], "label": e["label"], "skater": e.get("skater"), "goalie": e.get("goalie")} for e in s["events"]],
        "views": s["views"],
    }
