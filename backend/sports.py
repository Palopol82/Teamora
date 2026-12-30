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
    ("GK", "Goalkeeper", .045, .50, .08, .50), ("LB", "Left Back", .20, .12, .30, .10),
    ("LCB", "Left Center Back", .20, .37, .20, .38), ("CB", "Center Back", .18, .50, .20, .50),
    ("RCB", "Right Center Back", .20, .63, .20, .62), ("RB", "Right Back", .20, .88, .30, .90),
    ("CDM", "Defensive Midfielder", .34, .50, .45, .50), ("LM", "Left Midfielder", .45, .12, .62, .08),
    ("LCM", "Left Central Midfielder", .42, .33, .55, .32), ("CM", "Central Midfielder", .44, .50, .55, .50),
    ("RCM", "Right Central Midfielder", .42, .67, .55, .68), ("RM", "Right Midfielder", .45, .88, .62, .92),
    ("CAM", "Attacking Midfielder", .52, .50, .70, .50), ("LW", "Left Winger", .58, .14, .78, .18),
    ("RW", "Right Winger", .58, .86, .78, .82), ("ST", "Striker", .64, .50, .84, .50),
]

def _hx(x, base, k):
    return round(base + k * (x - 0.44), 3)


# American football - own team attacks to the right; offense lines up left of the line of scrimmage (x .44), defense too (our D defends our half)
_AF = [
    ("QB", "Quarterback", .380, .50), ("RB", "Running Back", .290, .50), ("FB", "Fullback", .335, .50),
    ("WR1", "Wide Receiver (X)", .440, .06), ("WR2", "Wide Receiver (Z)", .440, .94), ("SWR", "Slot Receiver", .420, .82),
    ("TE", "Tight End", .440, .64),
    ("LT", "Left Tackle", .440, .42), ("LG", "Left Guard", .440, .46), ("C", "Center", .440, .50),
    ("RG", "Right Guard", .440, .54), ("RT", "Right Tackle", .440, .58),
    ("DE1", "Defensive End (left)", .400, .40), ("DT1", "Defensive Tackle (left)", .400, .47),
    ("DT2", "Defensive Tackle (right)", .400, .53), ("DE2", "Defensive End (right)", .400, .60),
    ("OLB1", "Outside Linebacker (left)", .360, .30), ("MLB", "Middle Linebacker", .360, .50),
    ("OLB2", "Outside Linebacker (right)", .360, .70),
    ("CB1", "Cornerback (left)", .400, .08), ("CB2", "Cornerback (right)", .400, .92),
    ("FS", "Free Safety", .260, .42), ("SS", "Strong Safety", .280, .62),
    ("K", "Kicker", .360, .50), ("P", "Punter", .280, .50),
]
AMFOOTBALL_POS = [(c, n, x, y, max(0.02, _hx(x, .50, 2)), y) for c, n, x, y in _AF]

# Rugby union - own team attacks to the right; set-piece structure (scrum) with the back line behind it
_RU = [
    ("LHP", "Loosehead Prop (1)", .450, .44), ("HK", "Hooker (2)", .450, .50), ("THP", "Tighthead Prop (3)", .450, .56),
    ("L1", "Lock (4)", .405, .47), ("L2", "Lock (5)", .405, .53),
    ("BF", "Blindside Flanker (6)", .360, .41), ("N8", "Number Eight (8)", .360, .50), ("OF", "Openside Flanker (7)", .360, .59),
    ("SH", "Scrum-half (9)", .310, .50), ("FH", "Fly-half (10)", .255, .44),
    ("IC", "Inside Centre (12)", .205, .37), ("OC", "Outside Centre (13)", .155, .29),
    ("LW", "Left Wing (11)", .115, .09), ("RW", "Right Wing (14)", .115, .91), ("FB", "Full-back (15)", .055, .50),
]
RUGBY_POS = [(c, n, x, y, round(.55 + 1.1 * (x - .42), 3), y) for c, n, x, y in _RU]


SPORTS = {
    "Basketball": {
        "label": "Basketball",
        "subs": {"mode": "free", "max": None, "reenter": True},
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
            {"name": "Full court", "asset": "basketball_full_v2.png", "kind": "Full", "rect": [0.0882, 0.1429, 0.8235, 0.7143]},
            {"name": "Half court", "asset": "basketball_half_v2.png", "kind": "Half", "halfRect": [0.15, 0.1429, 0.7, 0.7143]},
        ],
    },
    "Volleyball": {
        "label": "Volleyball",
        "subs": {"mode": "volleyball", "maxPerSet": 6, "libero": "L"},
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
        "views": [{"name": "Court", "asset": "volleyball_v2.png", "kind": "Full", "rect": [0.1311, 0.2078, 0.7377, 0.5844]}],
    },
    "Floorball": {
        "label": "Floorball",
        "subs": None,
        "starters": 6,
        "positions": [
            ("G", "Goalie", .10, .50, .03, .50), ("LD", "Left Defender", .25, .30, .28, .30),
            ("RD", "Right Defender", .25, .70, .28, .70), ("C", "Center", .50, .50, .60, .50),
            ("LW", "Left Wing", .62, .15, .70, .15), ("RW", "Right Wing", .62, .85, .70, .85),
        ],
        "lineup": ["G", "LD", "RD", "C", "LW", "RW"],
        "units": ["Line 1", "Line 2", "Line 3", "Line 4", "Goalies", "Power play", "Penalty kill"],
        "goalie_positions": ["G"],
        "sheets": {
            "skater": {"stats": ["Goals", "Assists", "PTS", "+/-", "PIM", "Shots"],
                       "derived": [{"col": "PTS", "op": "sum", "of": ["Goals", "Assists"]}]},
            "goalie": {"stats": ["Saves", "GA", "SA", "SV%", "Goals", "Assists"],
                       "derived": [{"col": "SA", "op": "sum", "of": ["Saves", "GA"]},
                                   {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}]},
        },
        "events": [
            {"code": "goal", "label": "Goal", "skater": {"Goals": 1, "Shots": 1}, "goalie": {"Goals": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}, "goalie": {"Assists": 1}},
            {"code": "shot", "label": "Shot", "skater": {"Shots": 1}},
            {"code": "pen", "label": "2-min penalty", "skater": {"PIM": 2}},
            {"code": "save", "label": "Goalie save", "goalie": {"Saves": 1}},
            {"code": "ga", "label": "Goal against", "goalie": {"GA": 1}},
        ],
        "views": [
            {"name": "Full court", "asset": "floorball_full_v2.png", "kind": "Full", "rect": [0.0652, 0.1154, 0.8696, 0.7692]},
            {"name": "Offensive half", "asset": "floorball_half_v2.png", "kind": "Half", "halfRect": [0.1154, 0.1154, 0.7692, 0.7692]},
        ],
    },
    "IceHockey": {
        "label": "Ice hockey",
        "subs": None,
        "starters": 6,
        "positions": [
            ("G", "Goalie", .08, .50, .03, .50), ("LD", "Left Defense", .22, .30, .30, .28),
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
            "goalie": {"stats": ["Saves", "GA", "SA", "SV%", "Goals", "Assists"],
                       "derived": [{"col": "SA", "op": "sum", "of": ["Saves", "GA"]},
                                   {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}]},
        },
        "events": [
            {"code": "goal", "label": "Goal", "skater": {"Goals": 1, "Shots": 1}, "goalie": {"Goals": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}, "goalie": {"Assists": 1}},
            {"code": "shot", "label": "Shot", "skater": {"Shots": 1}},
            {"code": "pen", "label": "2-min penalty", "skater": {"PIM": 2}},
            {"code": "hit", "label": "Hit", "skater": {"Hits": 1}},
            {"code": "save", "label": "Goalie save", "goalie": {"Saves": 1}},
            {"code": "ga", "label": "Goal against", "goalie": {"GA": 1}},
        ],
        "views": [
            {"name": "Full rink", "asset": "hockey_full_v2.png", "kind": "Full", "rect": [0.0455, 0.0833, 0.9091, 0.8333]},
            {"name": "Offensive zone", "asset": "hockey_half_v2.png", "kind": "Half", "halfRect": [0.0833, 0.0833, 0.8333, 0.8333]},
        ],
    },
    "Football": {
        "label": "Football",
        "subs": {"mode": "limited", "max": 5, "reenter": False},
        "starters": 11,
        "positions": FOOTBALL_POS,
        "lineup": ["GK", "LB", "LCB", "RCB", "RB", "CDM", "LCM", "RCM", "LW", "ST", "RW"],
        "units": [],
        "goalie_positions": ["GK"],
        "sheets": {
            "skater": {"stats": ["Goals", "Assists", "Shots", "Yellow", "Red", "Minutes"], "derived": []},
            "goalie": {"stats": ["Saves", "GA", "SA", "SV%", "Yellow", "Red", "Minutes", "Goals", "Assists"],
                       "derived": [{"col": "SA", "op": "sum", "of": ["Saves", "GA"]},
                                   {"col": "SV%", "op": "pct", "of": ["Saves", "SA"]}]},
        },
        "events": [
            {"code": "goal", "label": "Goal", "skater": {"Goals": 1}, "goalie": {"Goals": 1}},
            {"code": "ast", "label": "Assist", "skater": {"Assists": 1}, "goalie": {"Assists": 1}},
            {"code": "shot", "label": "Shot", "skater": {"Shots": 1}},
            {"code": "yel", "label": "Yellow card", "skater": {"Yellow": 1}, "goalie": {"Yellow": 1}},
            {"code": "red", "label": "Red card", "skater": {"Red": 1}, "goalie": {"Red": 1}},
            {"code": "save", "label": "Goalie save", "goalie": {"Saves": 1}},
            {"code": "ga", "label": "Goal against", "goalie": {"GA": 1}},
        ],
        "views": [
            {"name": "Full pitch", "asset": "football_full_v2.png", "kind": "Full", "rect": [0.0312, 0.0467, 0.9375, 0.9067]},
            {"name": "Half pitch / corners", "asset": "football_half_v2.png", "kind": "Half",
             "halfRect": [0.0467, 0.0593, 0.9067, 0.8898], "portrait": True, "defendersInBox": True},
        ],
    },

    "AmericanFootball": {
        "label": "American football",
        "subs": None,
        "starters": 11,
        "positions": AMFOOTBALL_POS,
        "lineup": ["QB", "RB", "WR1", "WR2", "SWR", "TE", "LT", "LG", "C", "RG", "RT"],
        "units": ["Offense", "Defense", "Special teams"],
        "unit_groups": [["Offense"], ["Defense"], ["Special teams"]],
        "goalie_positions": [],
        "sheets": {"skater": {"stats": ["TD", "XP", "FG", "PTS", "Pass Yds", "Rush Yds", "Rec Yds", "Tackles", "Sacks", "INT"],
                              "derived": [{"col": "PTS", "op": "wsum", "of": ["TD", "XP", "FG"], "w": [6, 1, 3]}]}},
        "events": [
            {"code": "td", "label": "Touchdown", "skater": {"TD": 1}, "pts": 6},
            {"code": "xp", "label": "Extra point", "skater": {"XP": 1}, "pts": 1},
            {"code": "fg", "label": "Field goal", "skater": {"FG": 1}, "pts": 3},
            {"code": "tkl", "label": "Tackle", "skater": {"Tackles": 1}},
            {"code": "sck", "label": "Sack", "skater": {"Sacks": 1, "Tackles": 1}},
            {"code": "int", "label": "Interception", "skater": {"INT": 1}},
            {"code": "two", "label": "2-point conversion / safety", "team": True, "pts": 2},
        ],
        "views": [
            {"name": "Full field", "asset": "amfootball_full_v2.png", "kind": "Full", "rect": [0.0238, 0.0506, 0.9524, 0.8989]},
            {"name": "Opponent half / red zone", "asset": "amfootball_half_v2.png", "kind": "Half", "halfRect": [0.0455, 0.0506, 0.9091, 0.8989]},
        ],
    },
    "Rugby": {
        "label": "Rugby",
        "subs": {"mode": "limited", "max": 8, "reenter": False},
        "starters": 15,
        "positions": RUGBY_POS,
        "lineup": ["LHP", "HK", "THP", "L1", "L2", "BF", "N8", "OF", "SH", "FH", "IC", "OC", "LW", "RW", "FB"],
        "units": [],
        "goalie_positions": [],
        "sheets": {"skater": {"stats": ["Tries", "Conv", "Pens", "Drops", "PTS", "Tackles", "Carries", "Yellow", "Red"],
                              "derived": [{"col": "PTS", "op": "wsum", "of": ["Tries", "Conv", "Pens", "Drops"], "w": [5, 2, 3, 3]}]}},
        "events": [
            {"code": "try", "label": "Try", "skater": {"Tries": 1}, "pts": 5},
            {"code": "con", "label": "Conversion", "skater": {"Conv": 1}, "pts": 2},
            {"code": "pen", "label": "Penalty goal", "skater": {"Pens": 1}, "pts": 3},
            {"code": "drop", "label": "Drop goal", "skater": {"Drops": 1}, "pts": 3},
            {"code": "tkl", "label": "Tackle", "skater": {"Tackles": 1}},
            {"code": "car", "label": "Carry", "skater": {"Carries": 1}},
            {"code": "yel", "label": "Yellow card (10 min)", "skater": {"Yellow": 1}},
            {"code": "red", "label": "Red card", "skater": {"Red": 1}},
        ],
        "views": [
            {"name": "Full pitch", "asset": "rugby_full_v2.png", "kind": "Full", "rect": [0.0238, 0.0395, 0.9524, 0.9211]},
            {"name": "Attacking half / 22", "asset": "rugby_half_v2.png", "kind": "Half", "halfRect": [0.0455, 0.0395, 0.9091, 0.9211]},
        ],
    },
}

# ---- scoreboard: points for us (pts) / for the opponent (opp); team events need no player ----
_POINTS = {"Basketball": {"2pt": 2, "3pt": 3, "ft": 1}, "Volleyball": {"kill": 1, "ace": 1, "blk": 1},
           "Floorball": {"goal": 1}, "IceHockey": {"goal": 1}, "Football": {"goal": 1}}
_OPP_EVENTS = {
    "Basketball": [("opp1", "Opponent +1", 1), ("opp2", "Opponent +2", 2), ("opp3", "Opponent +3", 3)],
    "Volleyball": [("oppp", "Opponent point", 1)],
    "Floorball": [("oppg", "Opponent goal", 1)], "IceHockey": [("oppg", "Opponent goal", 1)], "Football": [("oppg", "Opponent goal", 1)],
    "AmericanFootball": [("opp1", "Opponent extra point +1", 1), ("opp2", "Opponent +2", 2), ("opp3", "Opponent field goal +3", 3),
                         ("opp6", "Opponent touchdown +6", 6)],
    "Rugby": [("opp2", "Opponent conversion +2", 2), ("opp3", "Opponent penalty / drop goal +3", 3), ("opp5", "Opponent try +5", 5)],
}
for _k, _sp in SPORTS.items():
    for _e in _sp["events"]:
        if _k in _POINTS and _e["code"] in _POINTS[_k]:
            _e["pts"] = _POINTS[_k][_e["code"]]
        if _e["code"] == "ga":
            _e["opp"] = 1
    for _c, _l, _n in _OPP_EVENTS.get(_k, []):
        _ev = {"code": _c, "label": _l, "team": True, "opp": _n}
        if _c == "oppg":
            _ev["hidden"] = True      # v1.9.4: kept only so old matches still add up; "Goal against" replaces the button
        _sp["events"].append(_ev)
    _sp.setdefault("unit_groups", [[u] for u in _sp["units"]])
    _sp.setdefault("score", "sets" if _k == "Volleyball" else "total")
SPORTS["Volleyball"]["events"].append({"code": "opperr", "label": "Opponent error", "team": True, "pts": 1})
SPORTS["Volleyball"]["rotation"] = {"unit": "Rotation", "auto": ["L"]}
SPORTS["Floorball"]["unit_groups"] = [["Line 1", "Line 2", "Line 3", "Line 4"], ["Goalies"], ["Power play"], ["Penalty kill"]]
SPORTS["IceHockey"]["unit_groups"] = [["Forwards 1", "Forwards 2", "Forwards 3", "Forwards 4"], ["Defence 1", "Defence 2", "Defence 3"],
                                      ["Goalies"], ["Power play 1", "Power play 2"], ["Penalty kill 1", "Penalty kill 2"]]

# ---- v1.9.3: hard caps per line, the extra-attacker list, goalie / skater lines, assists that follow a goal
EXTRA = "Extra attacker"
for _k in ("Floorball", "IceHockey"):
    SPORTS[_k]["units"].append(EXTRA)
    SPORTS[_k]["unit_groups"].append([EXTRA])
    SPORTS[_k]["extra"] = {"unit": EXTRA, "max": 3}
    SPORTS[_k]["goalie_units"] = ["Goalies"]
SPORTS["Floorball"]["unit_caps"] = {"Line 1": 5, "Line 2": 5, "Line 3": 5, "Line 4": 5, "Goalies": 3, "Power play": 5, "Penalty kill": 4, EXTRA: 3}
SPORTS["IceHockey"]["unit_caps"] = {"Forwards 1": 3, "Forwards 2": 3, "Forwards 3": 3, "Forwards 4": 3, "Defence 1": 2, "Defence 2": 2,
                                    "Defence 3": 2, "Goalies": 3, "Power play 1": 5, "Power play 2": 5, "Penalty kill 1": 4,
                                    "Penalty kill 2": 4, EXTRA: 3}
SPORTS["AmericanFootball"]["unit_caps"] = {"Offense": 11, "Defense": 11, "Special teams": 11}
for _s in SPORTS.values():
    _s.setdefault("unit_caps", {})
    _s.setdefault("goalie_units", [])
    _s.setdefault("extra", None)
# an assist is logged together with the goal (the player picks the assisting players right after the goal)
ASSIST = {"Floorball": {"for": ["goal"], "max": 2}, "IceHockey": {"for": ["goal"], "max": 2},
          "Football": {"for": ["goal"], "max": 1}, "Basketball": {"for": ["2pt", "3pt"], "max": 1}}
for _k, _a in ASSIST.items():
    SPORTS[_k]["assist"] = _a
    for _e in SPORTS[_k]["events"]:
        if _e["code"] == "ast":
            _e["follows"] = True
for _s in SPORTS.values():
    _s.setdefault("assist", None)

DEFAULT_SPORT = "Football"


def sport_of(name: str) -> dict:
    return SPORTS.get(name) or SPORTS[DEFAULT_SPORT]


def is_goalie(sport: dict, position: str) -> bool:
    return position in sport["goalie_positions"]


def unit_problem(sport: dict, position: str, units: list):
    """Goalies belong only in the goalie lines, skaters only in the other lines. Returns a message or None."""
    if not sport["goalie_units"]:
        return None
    goalie = is_goalie(sport, position)
    for u in units:
        if goalie and u not in sport["goalie_units"]:
            return "A goalie can only be in the Goalies line."
        if not goalie and u in sport["goalie_units"]:
            return "Only goalies can be in the Goalies line."
    return None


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
            v.append(_fin(values[i]) if i < len(values) else 0.0)
        except (TypeError, ValueError):
            v.append(0.0)
    for d in sheet["derived"]:
        i = cols.index(d["col"])
        a = [v[cols.index(c)] for c in d["of"]]
        if d["op"] == "sum":
            v[i] = sum(a)
        elif d["op"] == "wsum":
            v[i] = sum(x * w for x, w in zip(a, d["w"]))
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
        "subs": s.get("subs"),
        "positions": [{"code": c, "name": n, "x": x, "y": y, "hx": hx, "hy": hy} for c, n, x, y, hx, hy in s["positions"]],
        "lineup": s["lineup"],
        "units": s["units"],
        "unitGroups": s["unit_groups"],
        "unitCaps": s["unit_caps"],
        "goalieUnits": s["goalie_units"],
        "extra": s["extra"],
        "assist": s["assist"],
        "rotation": s.get("rotation"),
        "score": s["score"],
        "goaliePositions": s["goalie_positions"],
        "sheets": s["sheets"],
        "events": [{"code": e["code"], "label": e["label"], "skater": e.get("skater"), "goalie": e.get("goalie"),
                    "team": bool(e.get("team")), "pts": e.get("pts", 0), "opp": e.get("opp", 0),
                    "follows": bool(e.get("follows")), "hidden": bool(e.get("hidden"))} for e in s["events"]],
        "views": s["views"],
    }


def _fin(x):
    x = float(x)
    return x if x - x == 0 else 0.0
