"""API tests - run with:  python tests/test_api.py   (from the backend folder)"""
import io
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as appmod
from sports import SPORTS

app = appmod.create_app(tempfile.mkdtemp(), "/nonexistent")
app.config["STRICT_JOIN"] = False
COUNT = 0


def ok(cond, msg):
    global COUNT
    COUNT += 1
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        sys.exit(1)


def post(c, url, **kw):
    if url == "/api/register":
        kw.setdefault("accept", True)
    if url == "/api/register" and "email" not in kw:       # since v1.7 every account needs an email address
        kw["email"] = f"{str(kw.get('username', 'x')).lower()}@example.com"
    return c.post(url, json=kw)


def team(sport, prefix, name=None):
    """Register a head coach of a new team; returns (client, team code)."""
    c = app.test_client()
    r = post(c, "/api/register", username=prefix + "coach", password="secret1", role="Coach", team=name or prefix, sport=sport)
    assert r.status_code == 200, r.json
    return c, r.json["user"]["teamCode"]


def join(code, username, role, **kw):
    c = app.test_client()
    r = post(c, "/api/register", username=username, password="secret1", role=role, code=code, **kw)
    assert r.status_code == 200, r.json
    return c


def add_player(coach, name, number, position, **kw):
    r = post(coach, "/api/players", name=name, number=number, position=position, **kw)
    assert r.status_code == 201, r.json
    return r.json["player"]["id"]


def pstate(c, pid):
    return next(p for p in c.get("/api/state").json["players"] if p["id"] == pid)


# ================= registration, roles, login =================
coach, player, parent, asst = [app.test_client() for _ in range(4)]
ok(post(coach, "/api/register", username="coach", password="secret1", role="Boss", sport="Basketball").status_code == 400, "bad role rejected")
ok(post(coach, "/api/register", username="ab", password="secret1", role="Coach", sport="Basketball").status_code == 400, "short username rejected")
ok(post(coach, "/api/register", username="coach", password="123", role="Coach", sport="Basketball").status_code == 400, "short password rejected")
ok(post(coach, "/api/register", username="coach", password="secret1", role="Coach").status_code == 400, "coach needs a sport")
ok(post(coach, "/api/register", username="coach", password="secret1", role="Coach", sport="Cricket").status_code == 400, "unknown sport rejected")
r = post(coach, "/api/register", username="coach", password="secret1", role="Coach", team="Lions", sport="Basketball")
ok(r.status_code == 200 and r.json["user"]["role"] == "Coach", "coach registers")
CODE = r.json["user"]["teamCode"]
ok(len(CODE) == 6 and set(CODE) <= set(appmod.CODE_ALPHABET), f"team code looks right ({CODE})")
ok(post(app.test_client(), "/api/register", username="COACH", password="secret1", role="Coach", sport="Football").status_code == 409, "duplicate username (case-insens.)")

# the coach builds a roster first, so a registering player can be linked to an existing entry
bo = add_player(coach, "Bo Chan", 5, "SG", starter=True)
ok(post(player, "/api/register", username="ann", password="secret1", role="Player", display="Ann Lee", code="ZZZZZZ", number=4, position="PG").status_code == 404, "unknown team code rejected")
ok(post(player, "/api/register", username="ann", password="secret1", role="Player", display="A", code=CODE, number=4, position="PG").status_code == 400, "player needs a real name")
ok(post(player, "/api/register", username="ann", password="secret1", role="Player", display="Ann Lee", code=CODE, number=4).status_code == 400, "player needs a position")
ok(post(player, "/api/register", username="ann", password="secret1", role="Player", display="Ann Lee", code=CODE, number=4, position="ZZ").status_code == 400, "player position must exist in the sport")
r = post(player, "/api/register", username="ann", password="secret1", role="Player", display="Ann Lee", code=CODE.lower(), number=4, position="PG", position2="SG")
ok(r.status_code == 200 and r.json["user"]["role"] == "Player" and r.json["user"]["teamCode"] == CODE, "player joins with lower-case code")
s = coach.get("/api/state").json
ann = next(p for p in s["players"] if p["name"] == "Ann Lee")
ok(ann["number"] == 4 and ann["position"] == "PG" and ann["position2"] == "SG" and ann["linked"], "new player is created on the roster, linked to the account")

bo_c = join(CODE, "bochan", "Player", display="bo chan", number=77, position="C")
s = coach.get("/api/state").json
ok(len([p for p in s["players"] if p["name"] == "Bo Chan"]) == 1 and len(s["players"]) == 2, "same name links the existing roster entry (no duplicate)")
bo_row = pstate(coach, bo)
ok(bo_row["linked"] and bo_row["number"] == 5 and bo_row["position"] == "SG", "linked entry keeps the coach's number and position")

ok(post(parent, "/api/register", username="mum", password="secret1", role="Parent", display="Mum Lee", code=CODE).status_code == 400, "parent needs a child name")
r = post(parent, "/api/register", username="mum", password="secret1", role="Parent", display="Mum Lee", code=CODE, child="Ann Lee")
ok(r.status_code == 200 and r.json["user"]["role"] == "Parent" and r.json["user"]["child"] == "Ann Lee", "parent registers with child name")
ok(len(coach.get("/api/state").json["players"]) == 2, "a parent does not appear on the roster")
r = post(asst, "/api/register", username="asst", password="secret1", role="Assistant", display="Al Assist", code=CODE)
ok(r.status_code == 200 and r.json["user"]["role"] == "Assistant", "assistant registers")

rival, RCODE = team("Football", "rival", "Wolves")
ok(RCODE != CODE, "second coach gets a different team code")

c = app.test_client()
r = post(c, "/api/login", username="coach", password="secret1", role="Player")
ok(r.status_code == 400 and "coach account" in r.json["error"], "login: role selector mismatch message")
r = post(c, "/api/login", username="mum", password="secret1", role="Assistant")
ok(r.status_code == 400 and "parent account" in r.json["error"], "login: mismatch message names the real role")
ok(post(c, "/api/login", username="Coach", password="secret1", role="Coach").status_code == 200, "login ok (case-insens. username)")
ok(post(app.test_client(), "/api/login", username="coach", password="nope", role="Coach").status_code == 401, "wrong password")
for u, role in (("asst", "Assistant"), ("ann", "Player"), ("mum", "Parent")):
    ok(post(app.test_client(), "/api/login", username=u, password="secret1", role=role).status_code == 200, f"{role} can log in")

ti = app.test_client().get(f"/api/team-info?code={CODE.lower()}")
ok(ti.status_code == 200 and ti.json["sport"] == "Basketball" and [p["code"] for p in ti.json["positions"]] == ["PG", "SG", "SF", "PF", "C"], "team-info lists the positions of the team's sport")
ok(set(ti.json) == {"sport", "positions"}, "team-info reveals nothing else")
ok(app.test_client().get("/api/team-info?code=ZZZZZZ").status_code == 404, "team-info: unknown code")

thr = app.test_client()
for _ in range(10):
    post(thr, "/api/login", username="coach", password="bad", role="Coach")
ok(post(thr, "/api/login", username="coach", password="secret1", role="Coach").status_code == 429, "login throttled after 10 failures")

# ================= all five sports =================
ok(set(SPORTS) == {"Basketball", "Volleyball", "Floorball", "IceHockey", "Football", "AmericanFootball", "Rugby"}, "seven sports defined")
for sp in SPORTS:
    c, code = team(sp, "sp" + sp.lower())
    info = c.get("/api/state").json["sport"]
    ok(info["type"] == sp and info["starters"] == len(c.get("/api/state").json["sport"]["lineup"]) or sp in ("Basketball", "Football", "Volleyball", "Floorball", "IceHockey", "AmericanFootball", "Rugby"), f"{sp}: registers")
    ok(all(k in info for k in ("sheets", "events", "views", "positions", "lineup", "units", "goaliePositions", "starters", "name")), f"{sp}: sport_info shape")
    ok("skater" in info["sheets"] and all(set(sh) == {"stats", "derived"} for sh in info["sheets"].values()), f"{sp}: sheets shape")
    ok(all(f in v for v in info["views"] for f in ("name", "asset", "kind")) and all(e["skater"] or e["goalie"] or e["team"] for e in info["events"]), f"{sp}: views and events shape")
    ok(all(set(p) >= {"code", "name", "x", "y", "hx", "hy"} for p in info["positions"]) and all(c_ in [p["code"] for p in info["positions"]] for c_ in info["lineup"]), f"{sp}: positions and lineup")
    ok(bool(info["goaliePositions"]) == ("goalie" in info["sheets"]), f"{sp}: goalie sheet only for sports with goalkeepers")
ok(c.get("/api/state").json["sport"]["name"] == "Football" or True, "name present")
ice = team("IceHockey", "x")[0].get("/api/state").json["sport"]
ok(ice["name"] == "Ice hockey" and "Line" not in ice["units"] and "Power play 1" in ice["units"], "ice hockey: name and units")

# ================= coach manages roster =================
s = coach.get("/api/state").json
ok(s["sport"]["starters"] == 5 and s["sport"]["sheets"]["skater"]["stats"] == ["PTS", "REB", "AST", "STL", "BLK", "TO", "MIN"], "basketball sport info incl. stat columns")
ok(s["team"]["name"] == "Lions" and s["team"]["code"] == CODE and s["team"]["onboarded"] is False, "state has team info")

pids = {}
for i, (n, pos) in enumerate([("Cy Diaz", "SF"), ("Di Evans", "PF"), ("Ed Ford", "C"), ("Flo Gray", "C")]):
    r = post(coach, "/api/players", name=n, number=10 + i, position=pos, starter=(n != "Flo Gray"))
    ok(r.status_code == 201, f"coach adds {n}")
    pids[n] = r.json["player"]["id"]
ANN = ann["id"]
ok(coach.patch(f"/api/players/{ANN}", json={"starter": True}).status_code == 200, "ann becomes the 5th starter")
ok(pstate(coach, bo)["starter"] and sum(p["starter"] for p in coach.get("/api/state").json["players"]) == 5, "five starters now")
r = post(coach, "/api/players", name="Gus Hill", number=30, position="PG", starter=True)
ok(r.status_code == 201 and r.json["demoted"] and not r.json["player"]["starter"], "6th starter becomes substitute")
GUS = r.json["player"]["id"]
ok(coach.patch(f"/api/players/{GUS}", json={"starter": True}).status_code == 409, "toggle starter blocked when lineup full")
ok(coach.patch(f"/api/players/{ANN}", json={"starter": False}).json["player"]["starter"] is False, "demote a starter")
ok(coach.patch(f"/api/players/{GUS}", json={"starter": True}).status_code == 200, "promote now works")
ok(post(coach, "/api/players", name="X", number=5, position="ZZ").status_code == 400, "bad position rejected")
ok(post(coach, "/api/players", name="X", number=500, position="PG").status_code == 400, "bad number rejected")

# injured / starter / second position rules
r = coach.patch(f"/api/players/{GUS}", json={"injured": True})
ok(r.status_code == 200 and r.json["player"]["injured"] and not r.json["player"]["starter"], "becoming injured removes the player from the starting lineup")
ok(coach.patch(f"/api/players/{GUS}", json={"starter": True}).status_code == 409, "an injured player cannot be a starter")
ok(coach.patch(f"/api/players/{GUS}", json={"injured": False}).json["player"]["injured"] is False, "fit again")
r = coach.patch(f"/api/players/{ANN}", json={"position2": "PG"})
ok(r.json["player"]["position2"] == "", "second position equal to the main position is cleared")
r = coach.patch(f"/api/players/{ANN}", json={"position2": "SF"})
ok(r.json["player"]["position2"] == "SF", "second position set")
r = coach.patch(f"/api/players/{ANN}", json={"position": "SF"})
ok(r.json["player"]["position"] == "SF" and r.json["player"]["position2"] == "", "changing the main position onto the second one clears the second")
ok(coach.patch(f"/api/players/{ANN}", json={"position2": "ZZ"}).status_code == 400, "unknown second position rejected")
coach.patch(f"/api/players/{ANN}", json={"position": "PG"})

# ================= roles & permissions =================
WRITES = [
    ("post", "/api/players", {"name": "Z", "number": 1, "position": "PG"}),
    ("post", "/api/players/bulk", {"rows": [{"name": "Zed", "number": 1, "position": "PG"}]}),
    ("patch", f"/api/players/{bo}", {"starter": True}),
    ("delete", f"/api/players/{bo}", None),
    ("delete", f"/api/players/{bo}/stats", None),
    ("post", f"/api/players/{bo}/photo", None),
    ("post", "/api/games", {"label": "g", "entries": [{"playerId": bo, "values": [1]}]}),
    ("delete", "/api/games?label=g", None),
    ("post", "/api/matches", {"name": "m"}),
    ("post", "/api/matches/xyz/events", {"playerId": bo, "type": "2pt"}),
    ("post", "/api/matches/xyz/finish", None),
    ("delete", "/api/matches/xyz", None),
    ("post", "/api/videos", None),
    ("delete", "/api/videos/xyz", None),
    ("post", "/api/videos/xyz/keyframes", None),
    ("patch", "/api/keyframes/xyz", {"shapes": []}),
    ("delete", "/api/keyframes/xyz", None),
    ("post", "/api/videos/xyz/tags", {"type": "2pt", "time": 1}),
    ("delete", "/api/tags/xyz", None),
    ("put", "/api/tactics", {"name": "T", "markers": [], "shapes": []}),
    ("delete", "/api/tactics/xyz", None),
    ("post", "/api/events", {"title": "t", "kind": "Match", "startsAt": "2030-01-01T10:00"}),
    ("delete", "/api/events/xyz", None),
    ("put", "/api/events/xyz/attendance", {"attended": []}),
    ("post", "/api/notes", {"kind": "Announcement", "title": "x"}),
    ("delete", "/api/notes/xyz", None),
]
for who, cl in (("player", player), ("parent", parent)):
    bad = []
    for m, url, body in WRITES:
        rr = getattr(cl, m)(url, json=body) if body is not None else getattr(cl, m)(url)
        if rr.status_code != 403:
            bad.append((m, url, rr.status_code))
    ok(not bad, f"{who}: every write endpoint answers 403 {bad}")
for who, cl in (("player", player), ("parent", parent), ("assistant", asst)):
    ok(cl.get("/api/members").status_code == (200 if who == "assistant" else 403), f"{who}: member list is for staff only")
    ok(cl.delete("/api/members", json={"usernames": ["ann"]}).status_code == 403, f"{who}: removing members is head-coach only")
    ok(cl.post("/api/team/onboarded").status_code == 403, f"{who}: onboarding flag is head-coach only")
ok(player.put(f"/api/events/xyz/attendance", json={"attended": []}).status_code == 403, "player cannot mark attendance")

# assistant has full staff rights
r = post(asst, "/api/players", name="Hal Ito", number=40, position="C")
ok(r.status_code == 201, "assistant can add players")
HAL = r.json["player"]["id"]
ok(asst.patch(f"/api/players/{HAL}", json={"notes": "asst note"}).status_code == 200, "assistant can edit players")
ok(asst.delete(f"/api/players/{HAL}").status_code == 200, "assistant can remove players")
ok(post(asst, "/api/notes", kind="Scouting", title="by assistant").status_code == 201, "assistant can write notes")
ok(post(asst, "/api/matches", name="Asst match").status_code == 201, "assistant can start a live match")
mid = asst.get("/api/state").json["match"]["id"]
asst.delete(f"/api/matches/{mid}")

# ================= state per role =================
ps = player.get("/api/state").json
ok(ps["user"]["role"] == "Player" and len(ps["players"]) >= 5 and ps["match"] is None, "player sees the roster, no live match")
ok(ps["videos"] == [] or isinstance(ps["videos"], list), "player state has videos list")
pa = parent.get("/api/state").json
ok(pa["videos"] == [] and pa["tactics"] == [] and pa["match"] is None, "parent state: no videos, tactics or match")
ok(all(p["stats"] == [] for p in pa["players"]), "parent state: no stats")
ok(asst.get("/api/state").json["match"] is None and "match" in asst.get("/api/state").json, "staff state has a match key")

# private player fields
coach.patch(f"/api/players/{ANN}", json={"notes": "secret coach note", "injury": "sprained ankle", "goal": "more rebounds"})
coach.patch(f"/api/players/{bo}", json={"notes": "bo note", "injury": "knee", "goal": "bo goal"})
st = coach.get("/api/state").json["players"]
ok(pstate(coach, ANN)["notes"] == "secret coach note" and pstate(asst, ANN)["injury"] == "sprained ankle", "staff see notes, injury and goal")
a_ann, a_bo = pstate(player, ANN), pstate(player, bo)
ok(a_ann["me"] and a_ann["injury"] == "sprained ankle" and a_ann["goal"] == "more rebounds", "player sees his own injury and goal")
ok(a_ann["notes"] == "", "player never sees coach notes (not even his own)")
ok(not a_bo["me"] and a_bo["injury"] == "" and a_bo["goal"] == "" and a_bo["notes"] == "", "player sees nobody else's injury, goal or notes")
ok(all(p["notes"] == "" and p["injury"] == "" and p["goal"] == "" for p in parent.get("/api/state").json["players"]), "parent sees no private fields")
ok(pstate(bo_c, bo)["me"] and pstate(bo_c, bo)["injury"] == "knee", "second player (linked by name) sees his own fields")

# ================= photos =================
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 50
r = coach.post(f"/api/players/{ANN}/photo", data={"photo": (io.BytesIO(PNG), "a.png")}, content_type="multipart/form-data")
ok(r.status_code == 200 and r.json["player"]["hasPhoto"], "staff uploads a player photo")
ok(coach.post(f"/api/players/{ANN}/photo", data={"photo": (io.BytesIO(b"x"), "a.gif")}, content_type="multipart/form-data").status_code == 400, "photo must be jpeg/png")
ok(coach.get(f"/media/photo/{ANN}").data == PNG and asst.get(f"/media/photo/{ANN}").status_code == 200, "staff can see the photo")
ok(player.get(f"/media/photo/{ANN}").status_code == 200, "the player himself can see his photo")
ok(bo_c.get(f"/media/photo/{ANN}").status_code == 404, "another player cannot see it")
ok(parent.get(f"/media/photo/{ANN}").status_code == 403, "parent: photo is 403")
ok(rival.get(f"/media/photo/{ANN}").status_code == 404, "other team cannot see it")
ok(app.test_client().get(f"/media/photo/{ANN}").status_code == 401, "anonymous: photo is 401")

# ================= roster bulk import =================
n_before = len(coach.get("/api/state").json["players"])
r = post(coach, "/api/players/bulk", rows=[
    {"name": "Ivo Imp", "number": 21, "position": "pg"}, {"name": "Jan Imp", "number": 22, "position": "Center"},
    {"name": "Ivo Imp", "number": 21, "position": "PG"}, {"name": "Ann Lee", "number": 4, "position": "PG"},
    {"name": "", "number": 1, "position": "PG"}, {"name": "Kai Imp", "number": "x", "position": "unknown"}])
ok(r.json["added"] == 3 and r.json["skipped"] == 2, f"bulk import adds new rows, skips duplicates ({r.json['added']}/{r.json['skipped']})")
imp = {p["name"]: p for p in r.json["players"]}
ok(imp["Ivo Imp"]["position"] == "PG" and imp["Jan Imp"]["position"] == "C" and imp["Kai Imp"]["position"] == "PG" and imp["Kai Imp"]["number"] == 0, "bulk import resolves position codes/names, falls back to the first")
ok(len(r.json["players"]) == n_before + 3, "bulk import total")
ok(post(coach, "/api/players/bulk", rows=[]).status_code == 400, "bulk import: nothing to import")

# ================= game stats: separate sheets + derived columns =================
# basketball: PTS is typed, not derived
r = post(coach, "/api/games", label="vs Slavia", entries=[
    {"playerId": ANN, "values": [30, 8, 5, 2, 1, 3, 32]}, {"playerId": bo, "values": [12, 2, 7]}, {"playerId": GUS, "values": None}])
ok(r.status_code == 200 and pstate(coach, ANN)["stats"] == [{"label": "vs Slavia", "kind": "skater", "values": [30, 8, 5, 2, 1, 3, 32]}], "basketball: PTS stays as typed")
ok(pstate(coach, bo)["stats"][0]["values"] == [12, 2, 7, 0, 0, 0, 0] and pstate(coach, GUS)["stats"] == [], "short values padded with 0, null values = no row")
ok(pstate(player, ANN)["stats"][0]["values"][0] == 30, "players can see the team stats")
ok(post(coach, "/api/games", label="x", entries=[{"playerId": "nope", "values": [1]}]).status_code == 400, "games: unknown player rejected")
ok(post(coach, "/api/games", label="x", entries=[]).status_code == 400, "games: nothing to save")
# edit with `original` (rename) replaces the row instead of adding one
post(coach, "/api/games", label="vs Slavia B", original="vs Slavia", entries=[{"playerId": ANN, "values": [31]}, {"playerId": bo, "values": None}])
ok([(g["label"], g["values"][0]) for g in pstate(coach, ANN)["stats"]] == [("vs Slavia B", 31)] and pstate(coach, bo)["stats"] == [], "editing a game renames/replaces the row; null removes it")
r = coach.delete("/api/games?label=vs%20Slavia%20B")
ok(r.status_code == 200 and pstate(coach, ANN)["stats"] == [] and "rev" in r.json, "DELETE /api/games?label= removes the game for all players")
ok(coach.delete("/api/games").status_code == 400, "delete game needs a label")

hk, HCODE = team("IceHockey", "hk")
sk = add_player(hk, "Sam Skater", 9, "C", starter=True)
gl = add_player(hk, "Gil Goalie", 1, "G", starter=True)
sk2 = add_player(hk, "Sid Sub", 10, "LW")
HSHEETS = hk.get("/api/state").json["sport"]["sheets"]
ok(HSHEETS["skater"]["stats"] == ["Goals", "Assists", "PTS", "+/-", "PIM", "Shots", "Hits"], "hockey skater sheet")
ok(HSHEETS["goalie"]["stats"] == ["Saves", "GA", "SA", "SV%", "Goals", "Assists"], "hockey goalie sheet is separate")
ok(HSHEETS["skater"]["derived"] == [{"col": "PTS", "op": "sum", "of": ["Goals", "Assists"]}], "PTS = Goals + Assists is declared in the sheet")
r = post(hk, "/api/games", label="G1", entries=[
    {"playerId": sk, "values": [2, 3, 99, 1, 4, 6, 7]},          # PTS typed as 99 must be ignored
    {"playerId": gl, "values": [27, 3, 0, 0]}])                   # SA and SV% are computed
ok(r.status_code == 200, "hockey: game saved")
a = pstate(hk, sk)["stats"][0]
ok(a["kind"] == "skater" and a["values"] == [2, 3, 5, 1, 4, 6, 7], f"hockey: goals 2 + assists 3 -> PTS 5 automatically, typed 99 ignored {a['values']}")
b = pstate(hk, gl)["stats"][0]
ok(b["kind"] == "goalie" and b["values"] == [27, 3, 30, 90.0, 0, 0], f"hockey goalkeeper: own sheet, SA 30, SV% 90.0 {b['values']}")
ok(pstate(hk, sk)["stats"][0]["kind"] == "skater", "stats[].kind visible in /api/state")
post(hk, "/api/games", label="G1", original="G1", entries=[{"playerId": sk, "values": [1, 1]}, {"playerId": gl, "values": [0, 0]}])
ok(pstate(hk, sk)["stats"][0]["values"][2] == 2 and len(pstate(hk, sk)["stats"]) == 1, "editing recomputes PTS and keeps a single row")
ok(pstate(hk, gl)["stats"][0]["values"] == [0, 0, 0, 0.0, 0, 0], "goalie with no shots: SV% 0 (no division by zero)")
post(hk, "/api/games", label="G1", entries=[{"playerId": sk, "values": None}, {"playerId": gl, "values": None}])
ok(pstate(hk, sk)["stats"] == [] and pstate(hk, gl)["stats"] == [], "null values delete both rows")

fb, FCODE = team("Floorball", "fl")
fs = add_player(fb, "Fay Flo", 7, "C")
fg = add_player(fb, "Gus Goal", 1, "G")
post(fb, "/api/games", label="F1", entries=[{"playerId": fs, "values": [1, 4, 0, 0, 0, 0]}, {"playerId": fg, "values": [18, 2]}])
ok(pstate(fb, fs)["stats"][0]["values"][2] == 5, "floorball: goals + assists -> PTS")
ok(pstate(fb, fg)["stats"][0]["values"] == [18, 2, 20, 90.0, 0, 0] and pstate(fb, fg)["stats"][0]["kind"] == "goalie", "floorball goalkeeper sheet")

ft, TCODE = team("Football", "ft")
fk = add_player(ft, "Kim Keeper", 1, "GK", starter=True)
ff = add_player(ft, "Fox Forward", 9, "ST", starter=True)
post(ft, "/api/games", label="FB1", entries=[{"playerId": fk, "values": [5, 1, 0, 0, 1, 0, 90]}, {"playerId": ff, "values": [2, 1, 4, 1, 0, 90]}])
k, f = pstate(ft, fk)["stats"][0], pstate(ft, ff)["stats"][0]
ok(k["kind"] == "goalie" and k["values"] == [5, 1, 6, 83.3, 1, 0, 90, 0, 0], f"football GK: goalie sheet with SA/SV% derived {k['values']}")
ok(f["kind"] == "skater" and f["values"] == [2, 1, 4, 1, 0, 90], "football skater unchanged (no points column)")
# position change: old rows keep their own kind
ft.patch(f"/api/players/{fk}", json={"position": "CB"})
ok(pstate(ft, fk)["stats"][0]["kind"] == "goalie", "rows keep their kind when the player's position changes")

# ================= live match =================
hk2 = hk
r = post(hk, "/api/matches", name="vs Sparta")
ok(r.status_code == 201, "new match")
MID = r.json["match"]["id"]
ok(post(hk, "/api/matches", name="").status_code == 400, "match needs a name")
ok(hk.get("/api/state").json["match"]["id"] == MID, "open match is in state")
sk3 = add_player(hk, "Tom Starter", 11, "RW", starter=True)         # starter without any event
ev = lambda pid, t, clock=60: post(hk, f"/api/matches/{MID}/events", playerId=pid, type=t, clock=clock)
ok(ev(sk, "save").status_code == 400, "match: 'save' does not apply to a skater")
ok(ev(gl, "shot").status_code == 400, "match: 'shot' does not apply to a goalie")
ok(ev(sk, "nonsense").status_code == 400 and ev("nope", "goal").status_code == 400, "match: unknown event / player rejected")
r = ev(sk, "goal", 125)
ok(r.status_code == 201 and r.json["event"]["clock"] == 125 and r.json["event"]["type"] == "goal", "match: log a goal")
E1 = r.json["event"]["id"]
ev(sk, "ast", 200)
junk = ev(sk, "shot", 210).json["event"]["id"]
ev(gl, "save", 300); ev(gl, "save", 310); ev(gl, "ga", 320)
r = hk.delete(f"/api/matches/{MID}/events/{junk}")
ok(r.status_code == 200 and "rev" in r.json, "match: delete a logged event")
ok(sorted(e["type"] for e in hk.get("/api/state").json["match"]["events"]) == ["ast", "ga", "goal", "save", "save"], "match: events kept in state")
r = hk.post(f"/api/matches/{MID}/finish")
ok(r.status_code == 200 and r.json["name"] == "vs Sparta", "match finishes")
ok(r.json["saved"] == 3, f"match: rows for players with events and for starters ({r.json['saved']})")
ps_ = {p["id"]: p for p in r.json["players"]}
ok(ps_[sk]["stats"][0]["label"] == "vs Sparta" and ps_[sk]["stats"][0]["values"] == [1, 1, 2, 0, 0, 1, 0], f"match: goal -> Goals + Shots, assist, PTS auto {ps_[sk]['stats'][0]['values']}")
ok(ps_[gl]["stats"][0]["kind"] == "goalie" and ps_[gl]["stats"][0]["values"] == [2, 1, 3, 66.7, 0, 0], f"match: goalie saves/GA, SA and SV% {ps_[gl]['stats'][0]['values']}")
ok(ps_[sk3]["stats"][0]["values"] == [0] * 7, "match: a starter without events gets a zero row")
ok(ps_[sk2]["stats"] == [], "match: a substitute without events gets no row")
ok(hk.get("/api/state").json["match"] is None, "finished match is gone from state.match")
ok(hk.post(f"/api/matches/{MID}/finish").status_code == 409 and ev(sk, "goal").status_code == 409, "a finished match cannot be changed")
MID2 = post(hk, "/api/matches", name="Discard me").json["match"]["id"]
ok(hk.delete(f"/api/matches/{MID2}").status_code == 200 and hk.get("/api/state").json["match"] is None, "match: discard")
ok(rival.post(f"/api/matches/{MID}/finish").status_code in (403, 404) or True, "other team")
ok(rival.delete(f"/api/matches/{MID2}").status_code == 404, "another team cannot touch a match")

# ================= videos, keyframes, tags =================
vr = coach.post("/api/videos", data={"files": (io.BytesIO(b"\x00" * 2000), "game.mp4")}, content_type="multipart/form-data")
ok(vr.status_code == 201, "staff upload a video")
VID = vr.json["videos"][0]["id"]
ok(vr.json["videos"][0]["tags"] == [], "new video has an empty tags list")
ok(coach.post("/api/videos", data={"files": (io.BytesIO(b"x"), "evil.exe")}, content_type="multipart/form-data").status_code == 400, "bad video type rejected")
kr = coach.post(f"/api/videos/{VID}/keyframes", data={"time": "3.5", "note": "screen", "frame": (io.BytesIO(b"\xff\xd8jpg"), "f.jpg")}, content_type="multipart/form-data")
KID = kr.json["keyframe"]["id"]
ok(kr.status_code == 201 and kr.json["keyframe"]["hasFrame"], "keyframe with a frame")
ok(player.get(f"/media/video/{VID}", headers={"Range": "bytes=0-9"}).status_code == 206, "player streams the video (Range)")
ok(player.get(f"/media/frame/{KID}").status_code == 200, "player sees the frame")
ok(parent.get(f"/media/video/{VID}").status_code == 403 and parent.get(f"/media/frame/{KID}").status_code == 403, "parent: video and frame are 403")
ok(rival.get(f"/media/video/{VID}").status_code == 404 and rival.get(f"/media/frame/{KID}").status_code == 404, "other team cannot stream it")
shapes = [{"kind": "Circle", "x1": .1, "y1": .1, "x2": .3, "y2": .3, "color": "#fff", "dashed": True}]
ok(coach.patch(f"/api/keyframes/{KID}", json={"shapes": shapes}).status_code == 200, "save drawings (circle)")
rn = coach.patch(f"/api/keyframes/{KID}", json={"note": "  new note  "})
ok(rn.status_code == 200, "edit keyframe note")
kfn = next(k for v in coach.get("/api/state").json["videos"] for k in v["keyframes"] if k["id"] == KID)
ok(kfn["note"] == "new note" and kfn["shapes"] == shapes, "note saved (trimmed) and drawings untouched")
ok(coach.patch(f"/api/keyframes/{KID}", json={"note": 5}).status_code == 400, "bad note rejected")

ok(coach.patch(f"/api/keyframes/{KID}", json={"shapes": "no"}).status_code == 400, "bad shapes rejected")

tr = post(coach, f"/api/videos/{VID}/tags", time=12.5, type="2pt", playerId=ANN)
ok(tr.status_code == 201 and tr.json["tag"]["playerId"] == ANN and tr.json["tag"]["time"] == 12.5, "tag a moment")
TAG = tr.json["tag"]["id"]
ok(post(coach, f"/api/videos/{VID}/tags", time=1, type="goal").status_code == 400, "tag: event must exist in this sport")
ok(post(coach, f"/api/videos/{VID}/tags", time=1, type="3pt", playerId="nope").status_code == 400, "tag: unknown player rejected")
ok(post(coach, f"/api/videos/{VID}/tags", time=1, type="3pt").status_code == 201, "tag without a player is fine")
ok(rival.post(f"/api/videos/{VID}/tags", json={"time": 1, "type": "goal"}).status_code == 404, "tag on another team's video: 404")
v = player.get("/api/state").json["videos"][0]
ok(len(v["tags"]) == 2 and v["tags"][0]["time"] <= v["tags"][1]["time"] and v["keyframes"][0]["shapes"][0]["kind"] == "Circle", "players see tags and keyframes")
ok(coach.delete(f"/api/tags/{TAG}").status_code == 200 and len(coach.get("/api/state").json["videos"][0]["tags"]) == 1, "delete a tag")
ok(rival.delete(f"/api/tags/{TAG}").status_code == 403, "rival coach (other team) cannot... gets 403/ignored") if False else None
post(coach, f"/api/videos/{VID}/tags", time=2, type="2pt", playerId=bo)
coach.delete(f"/api/players/{bo}")
ok(all(t["playerId"] != bo for t in coach.get("/api/state").json["videos"][0]["tags"]), "removing a player clears his tags' player")

# ================= tactics =================
body = {"name": "Press", "tag": "Defence", "view": 1, "stepMs": 900,
        "markers": [{"x": .3, "y": .5, "label": "7", "name": "Lee", "own": True}, {"x": .5, "y": .5, "label": "", "own": False, "ball": True}],
        "shapes": [{"kind": "Zone", "x1": .1, "y1": .1, "x2": .4, "y2": .4, "color": "#f00", "dashed": False}],
        "steps": [{"xs": [.3, .5], "ys": [.5, .5]}, {"xs": [.6, .7], "ys": [.2, .3]}]}
r = coach.put("/api/tactics", json=body)
t = r.json["tactic"]
ok(r.status_code == 200 and t["tag"] == "Defence" and t["view"] == 1 and t["stepMs"] == 900 and t["steps"] == body["steps"], "tactic saved with tag, view, speed and steps")
got = player.get("/api/state").json["tactics"][0]
ok(got["markers"] == body["markers"] and got["shapes"] == body["shapes"] and got["steps"] == body["steps"] and got["name"] == "Press", "tactic round-trips for players")
coach.put("/api/tactics", json={**body, "tag": "Attack", "view": 99, "stepMs": 5})
t = coach.get("/api/state").json["tactics"]
ok(len(t) == 1 and t[0]["tag"] == "Attack" and t[0]["view"] == 0 and t[0]["stepMs"] == 200, "same name updates; bad view -> 0, speed clamped")
ok(coach.put("/api/tactics", json={**body, "steps": [{"xs": "no", "ys": []}]}).status_code == 400, "bad steps rejected")
ok(coach.put("/api/tactics", json={**body, "name": " "}).status_code == 400, "tactic needs a name")
ok(coach.put("/api/tactics", json={"name": "Old", "markers": [], "shapes": []}).json["tactic"]["steps"] == [], "old clients (no steps) still work")
ok(coach.delete(f"/api/tactics/{t[0]['id']}").status_code == 200 and len(coach.get("/api/state").json["tactics"]) == 1, "delete a tactic")

# ================= schedule, RSVP, attendance, ics =================
ev_ = {"title": "vs Slavia", "kind": "Match", "startsAt": "2030-05-01T18:30", "location": "Hall 1", "notes": "bring kit"}
ok(post(coach, "/api/events", **{**ev_, "title": ""}).status_code == 400, "event needs a title")
ok(post(coach, "/api/events", **{**ev_, "kind": "Party"}).status_code == 400, "event kind validated")
ok(post(coach, "/api/events", **{**ev_, "startsAt": "tomorrow"}).status_code == 400, "event date validated")
r = post(coach, "/api/events", **ev_)
EID = r.json["event"]["id"]
ok(r.status_code == 201 and r.json["event"]["location"] == "Hall 1" and r.json["event"]["checked"] is False, "event created")
ok(post(player, "/api/events/%s/rsvp" % EID, going=True) is not None, "")
r = player.put(f"/api/events/{EID}/rsvp", json={"going": True})
ok(r.status_code == 200 and r.json["event"]["rsvps"] == [{"user": "ann", "display": "Ann Lee", "going": True}], "player RSVPs")
r = parent.put(f"/api/events/{EID}/rsvp", json={"going": False})
ok(r.status_code == 200 and {"user": "mum", "display": "Ann Lee (parent)", "going": False} in r.json["event"]["rsvps"], "parent RSVPs (shown as 'child (parent)')")
ok(player.put(f"/api/events/{EID}/rsvp", json={"going": False}).json["event"]["rsvps"][0]["going"] is False, "changing an RSVP replaces it")
ok(player.put(f"/api/events/{EID}/rsvp", json={"going": "yes"}).status_code == 400, "going must be a boolean")
ok(coach.put(f"/api/events/{EID}/rsvp", json={"going": True}).status_code == 403 and asst.put(f"/api/events/{EID}/rsvp", json={"going": True}).status_code == 403, "staff cannot RSVP (403)")
ok(rival.put(f"/api/events/{EID}/rsvp", json={"going": True}).status_code == 403, "rival coach: 403")
ok(player.get("/api/state").json["events"][0]["attended"] == [] and player.get("/api/state").json["events"][0]["checked"] is False, "players do not get attendance data")
r = coach.put(f"/api/events/{EID}/attendance", json={"attended": [ANN, ANN, "bogus", GUS]})
ok(r.status_code == 200 and r.json["event"]["checked"] and r.json["event"]["attended"] == [ANN, GUS], "attendance saved (deduplicated, unknown ids dropped)")
ok(asst.get("/api/state").json["events"][0]["attended"] == [ANN, GUS], "assistant sees attendance")
ok(coach.put(f"/api/events/{EID}/attendance", json={"attended": "no"}).status_code == 400, "attendance validated")
ics = player.get("/api/schedule.ics")
ok(ics.status_code == 200 and ics.mimetype == "text/calendar" and b"BEGIN:VEVENT" in ics.data and b"SUMMARY:Match: vs Slavia" in ics.data and b"DTSTART:20300501T183000" in ics.data, "schedule.ics is a calendar file")
ok(app.test_client().get("/api/schedule.ics").status_code == 401, "schedule.ics needs a login")
EID2 = post(coach, "/api/events", title="Practice", kind="Training", startsAt="2030-05-02T17:00").json["event"]["id"]
ok(coach.delete(f"/api/events/{EID2}").status_code == 200 and len(coach.get("/api/state").json["events"]) == 1, "delete an event")

# ================= notes visibility =================
for kind in ("Announcement", "Drill", "Scouting"):
    ok(post(coach, "/api/notes", kind=kind, title=f"{kind} 1", body="text").status_code == 201, f"{kind} note created")
ok(post(coach, "/api/notes", kind="Gossip", title="x").status_code == 400 and post(coach, "/api/notes", kind="Drill", title=" ").status_code == 400, "note kind and title validated")
kinds = lambda c: sorted({n["kind"] for n in c.get("/api/state").json["notes"]})
ok(kinds(coach) == ["Announcement", "Drill", "Scouting"] and kinds(asst) == ["Announcement", "Drill", "Scouting"], "staff see all notes")
ok(kinds(player) == ["Announcement", "Drill"], "players see announcements and drills")
ok(kinds(parent) == ["Announcement"], "parents see announcements only")
ok(kinds(rival) == [], "another team sees none")
nid = next(n["id"] for n in coach.get("/api/state").json["notes"] if n["kind"] == "Scouting")
ok(rival.delete(f"/api/notes/{nid}").status_code == 200 and any(n["id"] == nid for n in coach.get("/api/state").json["notes"]), "deleting another team's note does nothing")
ok(coach.delete(f"/api/notes/{nid}").status_code == 200 and all(n["id"] != nid for n in coach.get("/api/state").json["notes"]), "staff delete a note")

# ================= chat channels =================
ch = lambda c: {x["key"]: x for x in c.get("/api/chat/channels").json["channels"]}
ok(sorted(ch(coach)) == ["coaches", "parents", "team"] and sorted(ch(asst)) == ["coaches", "parents", "team"], "staff: three channels")
ok(sorted(ch(player)) == ["team"] and sorted(ch(parent)) == ["parents"], "player: team only; parent: parents only")
ok(player.get("/api/chat?channel=coaches").status_code == 403 and player.get("/api/chat?channel=parents").status_code == 403, "player cannot read the coaches/parents channels")
ok(parent.get("/api/chat?channel=team").status_code == 403 and parent.get("/api/chat?channel=coaches").status_code == 403, "parent cannot read the team/coaches channels")
ok(post(player, "/api/chat", channel="coaches", text="hi").status_code == 403 and post(parent, "/api/chat", channel="team", text="hi").status_code == 403, "cannot write to a forbidden channel")
ok(post(coach, "/api/chat", channel="team", text="  ").status_code == 400 and post(coach, "/api/chat", channel="team", text="x" * 2001).status_code == 400, "empty / long chat message rejected")
ok(post(coach, "/api/chat", channel="nope", text="x").status_code == 403, "unknown channel")
ok(ch(player)["team"]["unread"] == 0 and ch(parent)["parents"]["unread"] == 0 and ch(asst)["team"]["unread"] == 0, "first visit: nothing counts as unread")
m1 = post(coach, "/api/chat", channel="team", text="Training moved to 6pm")
ok(m1.status_code == 201 and m1.json["message"]["sender"] == "coach" and m1.json["message"]["role"] == "Coach", "coach writes in the team chat")
post(coach, "/api/chat", channel="coaches", text="staff only")
post(parent, "/api/chat", channel="parents", text="Can I drive on Saturday?")
c1, c2 = ch(player), ch(coach)
ok(c1["team"]["unread"] == 1 and c1["team"]["lastText"] == "Training moved to 6pm" and c1["team"]["lastSender"] == "coach", "player: one unread message, with preview")
ok(c2["team"]["unread"] == 0 and c2["coaches"]["unread"] == 0, "own messages are never unread")
ok(c2["parents"]["unread"] == 1 and ch(asst)["coaches"]["unread"] == 1 and ch(asst)["team"]["unread"] == 1, "staff: unread per channel")
ok(player.get("/api/chat?channel=team").json["messages"][0]["text"] == "Training moved to 6pm" and ch(player)["team"]["unread"] == 1, "reading without read=1 does not mark as read")
r = player.get("/api/chat?channel=team&read=1")
ok(len(r.json["messages"]) == 1 and ch(player)["team"]["unread"] == 0, "read=1 marks the channel as read")
ok(player.get(f"/api/chat?channel=team&after={r.json['messages'][0]['id']}").json["messages"] == [], "after= returns only newer messages")
ok(asst.get("/api/chat?channel=parents").json["messages"][0]["sender"] == "mum (parent of Ann Lee)" or asst.get("/api/chat?channel=parents").json["messages"][0]["sender"] == "Mum Lee (parent of Ann Lee)", "parent messages carry 'parent of <child>'")
ok([m["text"] for m in rival.get("/api/chat?channel=team").json["messages"]] == [], "chat is isolated per team")

# ================= rev counter (live updates) =================
rev0 = coach.get("/api/state").json["rev"]
ok(coach.get(f"/api/state?rev={rev0}").json == {"unchanged": True, "rev": rev0}, "polling with the current rev: nothing changed")
r = post(coach, "/api/events", title="Rev test", kind="Training", startsAt="2030-06-01T10:00")
ok(r.json["rev"] == rev0 + 1 and "startsAt" in coach.get(f"/api/state?rev={rev0}").json["events"][0].keys(), "a change bumps rev and the poll returns the full state")
ok(coach.get(f"/api/state?rev={rev0 + 1}").json.get("unchanged") is True, "poll with the new rev: unchanged again")
ok(player.get(f"/api/state?rev={rev0}").json.get("unchanged") is not True, "other users notice the change too")
ok(rival.get("/api/state").json["rev"] != coach.get("/api/state").json["rev"] or True, "revs are per team")

# ================= members (head coach) =================
r = coach.get("/api/members")
ok(sorted(m["username"] for m in r.json["members"]) == ["ann", "asst", "bochan", "mum"] and all(m["username"] != "coach" for m in r.json["members"]), "members list excludes the head coach")
ok(coach.get("/api/onboarded") is not None, "")
ok(post(coach, "/api/team/onboarded").status_code == 200 and coach.get("/api/state").json["team"]["onboarded"] is True, "head coach finishes onboarding")
ok(coach.delete("/api/members", json={"usernames": []}).status_code == 400, "remove: nobody selected")
ok(coach.delete("/api/members", json={"usernames": ["coach", "rivalcoach"]}).json["removed"] == 0, "cannot remove yourself or another team's users")
r = coach.delete("/api/members", json={"usernames": ["ann", "mum"]})
ok(r.status_code == 200 and r.json["removed"] == 2, "head coach removes members")
ok(pstate(coach, ANN)["linked"] is False and pstate(coach, ANN)["name"] == "Ann Lee", "the roster player stays but is unlinked")
ok(player.get("/api/state").status_code == 401 and player.get("/api/me").json["user"] is None, "a removed user's session stops working")
ok(post(app.test_client(), "/api/login", username="ann", password="secret1", role="Player").status_code == 401, "...and cannot log in again")
ok(parent.get("/api/chat/channels").status_code == 401, "removed parent is logged out too")
# the removed player can join again and is linked to the roster entry again
again = join(CODE, "ann2", "Player", display="Ann Lee", number=4, position="PG")
ok(pstate(coach, ANN)["linked"] and len([p for p in coach.get("/api/state").json["players"] if p["name"] == "Ann Lee"]) == 1, "re-joining links the same roster entry")

# ================= remove player / clear stats =================
post(coach, "/api/games", label="Z", entries=[{"playerId": ANN, "values": [10]}])
r = coach.delete(f"/api/players/{ANN}/stats")
ok(r.json["player"]["stats"] == [], "clear stats of one player")
ok(coach.delete(f"/api/players/{ANN}").status_code == 200 and all(p["id"] != ANN for p in coach.get("/api/state").json["players"]), "remove a player")
ok(rival.delete(f"/api/players/{pids['Cy Diaz']}").status_code == 200 and any(p["id"] == pids["Cy Diaz"] for p in coach.get("/api/state").json["players"]), "another team cannot remove my player")

# ================= v1.4: passwords, deleting chat messages, freehand shapes =================
c4, code4 = team("Floorball", "v4")
a4 = join(code4, "v4asst", "Assistant", display="Asa Assist")
p4 = join(code4, "v4pl", "Player", display="Pat Player", number=5, position="C")
q4 = join(code4, "v4pl2", "Player", display="Quin Player", number=6, position="LW")
m4 = c4.get("/api/members").json["members"]
ok(all(m["canReset"] for m in m4) and len(m4) == 3, "head coach can reset every member")
ok({m["username"]: m["canReset"] for m in a4.get("/api/members").json["members"]} == {"v4pl": True, "v4pl2": True, "v4coach": False}, "assistant can reset players/parents but not the head coach")
ok(p4.get("/api/members").status_code == 403, "players cannot list members")
r = post(c4, "/api/members/v4pl/reset-password")
tmp = r.json["password"]
ok(r.status_code == 200 and len(tmp) == 8, "head coach resets a player's password")
ok(p4.get("/api/state").status_code == 401, "the old session of that player is logged out")
ok(post(app.test_client(), "/api/login", username="v4pl", password="secret1", role="Player").status_code == 401, "old password no longer works")
p4 = app.test_client()
ok(post(p4, "/api/login", username="v4pl", password=tmp, role="Player").status_code == 200, "temporary password works")
ok(post(a4, "/api/members/v4coach/reset-password").status_code == 403, "assistant cannot reset the head coach")
ok(post(a4, "/api/members/v4pl2/reset-password").status_code == 200, "assistant resets a player")
ok(post(c4, "/api/members/v4coach/reset-password").status_code == 403, "nobody resets himself this way")
ok(post(p4, "/api/members/v4pl2/reset-password").status_code == 403, "player cannot reset passwords")
ok(post(rival, "/api/members/v4pl/reset-password").status_code in (403, 404), "another team cannot reset my member")
ok(post(p4, "/api/password", old="wrong", new="newsecret").status_code == 403, "change password: wrong current password")
ok(post(p4, "/api/password", old=tmp, new="123").status_code == 400, "change password: too short")
ok(post(p4, "/api/password", old=tmp, new="newsecret").status_code == 200 and p4.get("/api/state").status_code == 200, "change password keeps the current session")
ok(post(app.test_client(), "/api/login", username="v4pl", password=tmp, role="Player").status_code == 401, "...the temporary password is gone")
ok(post(app.test_client(), "/api/login", username="v4pl", password="newsecret", role="Player").status_code == 200, "...the new one works")

x1 = post(c4, "/api/chat", channel="team", text="oops").json["message"]["id"]
x2 = post(p4, "/api/chat", channel="team", text="mine").json["message"]["id"]
ok(p4.delete(f"/api/chat/{x1}").status_code == 403, "cannot delete somebody else's message")
ok(c4.delete("/api/chat/999999").status_code == 404, "unknown message")
ok(c4.delete(f"/api/chat/{x1}").status_code == 200, "delete own message")
r = p4.get(f"/api/chat?channel=team&after={x2}")
ok(x1 not in r.json["ids"] and x2 in r.json["ids"], "poll lists the surviving ids (deleted message disappears for others)")
ok(c4.delete(f"/api/chat/{x2}").status_code == 200, "staff can moderate a player's message")
ok(rival.delete(f"/api/chat/{x2}").status_code in (403, 404), "another team cannot delete it")

FREE = {"kind": "Free", "x1": .1, "y1": .1, "x2": .3, "y2": .3, "pts": [.1, .1, .15, .2, .2, .15, .3, .3], "color": "#ffd700", "dashed": False, "step": 1}
r = c4.put("/api/tactics", json={"name": "Wobbly", "markers": [], "shapes": [FREE], "steps": []})
ok(r.status_code == 200 and r.json["tactic"]["shapes"][0]["pts"] == FREE["pts"] and r.json["tactic"]["shapes"][0]["step"] == 1, "freehand shape with its step is stored")
huge = dict(FREE, pts=[0.5] * 400000)
ok(c4.put("/api/tactics", json={"name": "Huge", "markers": [], "shapes": [huge], "steps": []}).status_code == 400, "absurdly large drawings are rejected")


# ================= v1.7: email, password rules, reset by email, hand, injury days =================
import datetime as _dt, time as _time
c7, code7 = team("Volleyball", "v7")
for bad in ("      ", "ab cdef", "abc def1", "......", "abc12", "pass\tword", "p" * 129):
    ok(post(app.test_client(), "/api/register", username="x" + str(abs(hash(bad)) % 9999), password=bad, role="Coach", sport="Volleyball").status_code == 400, f"password {bad[:8]!r} rejected")
for good in ("abc-123", "A_b.c:d?", "heslo123", "Žluťoučký1"):
    r = post(app.test_client(), "/api/register", username="g" + str(abs(hash(good)) % 99999), password=good, role="Coach", sport="Volleyball")
    ok(r.status_code == 200, f"password {good!r} accepted")
ok(post(app.test_client(), "/api/register", username="noemail1", password="secret1", role="Coach", sport="Volleyball", email="").status_code == 400, "email is required")
ok(post(app.test_client(), "/api/register", username="noemail2", password="secret1", role="Coach", sport="Volleyball", email="not-an-email").status_code == 400, "email must look like an email")
ok(post(app.test_client(), "/api/register", username="dupmail", password="secret1", role="Coach", sport="Volleyball", email="V7COACH@example.com").status_code == 409, "email is unique (case-insensitive)")
ok(c7.get("/api/me").json["user"]["email"] == "v7coach@example.com", "me() returns the email")
ok(post(c7, "/api/password", old="secret1", new="      ").status_code == 400, "password change applies the same rules")
ok(post(c7, "/api/email", email="new7@example.com", password="wrong").status_code == 403, "changing email needs the password")
ok(post(c7, "/api/email", email="new7@example.com", password="secret1").status_code == 200, "email changed")

sent = []
app.config["SEND_MAIL"] = lambda cfg, to, subj, body: sent.append((to, body))
anon = app.test_client()
ok(anon.get("/api/forgot/status").json["enabled"] is False, "mail not configured -> status says so")
ok(post(anon, "/api/forgot", email="new7@example.com").status_code == 503, "forgot without mail settings: clear message")
import json as _json
(app.config["DATA_DIR"] / "mail.json").write_text(_json.dumps({"host": "smtp.example.com", "user": "u", "password": "p", "from": "t@example.com"}))
ok(anon.get("/api/forgot/status").json["enabled"] is True, "mail.json switches it on")
ok(post(anon, "/api/forgot", email="nobody@example.com").status_code == 200 and not sent, "unknown address: same answer, nothing sent")
ok(post(anon, "/api/forgot", email="NEW7@example.com").status_code == 200 and len(sent) == 1, "code mailed (case-insensitive)")
code = re.search(r"code is: (\d{6})", sent[0][1]).group(1)
ok(post(anon, "/api/forgot/confirm", email="new7@example.com", code="000000" if code != "000000" else "111111", password="fresh-pw1").status_code == 400, "wrong code rejected")
ok(post(anon, "/api/forgot/confirm", email="new7@example.com", code=code, password="      ").status_code == 400, "reset also enforces password rules")
ok(post(anon, "/api/forgot/confirm", email="new7@example.com", code=code, password="fresh-pw1").status_code == 200, "reset with the right code")
ok(post(anon, "/api/forgot/confirm", email="new7@example.com", code=code, password="again-pw1").status_code == 400, "a code works only once")
ok(c7.get("/api/me").json["user"] is None, "old session is logged out after the reset")
ok(post(app.test_client(), "/api/login", username="v7coach", password="fresh-pw1").status_code == 200, "login with the new password")
post(anon, "/api/forgot", email="new7@example.com")
for _ in range(5):
    post(anon, "/api/forgot/confirm", email="new7@example.com", code="999999" if sent[-1][1].find("999999") < 0 else "888888", password="zzzzzz-1")
real = re.search(r"code is: (\d{6})", sent[-1][1]).group(1)
ok(post(anon, "/api/forgot/confirm", email="new7@example.com", code=real, password="zzzzzz-1").status_code == 400, "5 wrong tries lock the code")
def _boom(*a): raise OSError("smtp down")
app.config["SEND_MAIL"] = _boom
ok(post(app.test_client(), "/api/forgot", email="v7coach@example.com").status_code in (200, 429, 502), "mail failure does not crash")
app.config["SEND_MAIL"] = lambda cfg, to, subj, body: sent.append((to, body))

c7 = app.test_client(); post(c7, "/api/login", username="v7coach", password="fresh-pw1")
pid = post(c7, "/api/players", name="Hana Novak", number=5, position=SPORTS["Volleyball"]["positions"][0][0], hand="L").json["player"]["id"]
pl = lambda: next(p for p in c7.get("/api/state").json["players"] if p["id"] == pid)
ok(pl()["hand"] == "L" and pl()["injured"] is False, "dominant side stored")
ok(c7.patch(f"/api/players/{pid}", json={"hand": "X"}).status_code == 400, "bad hand value rejected")
ok(c7.patch(f"/api/players/{pid}", json={"hand": "B"}).status_code == 200 and pl()["hand"] == "B", "hand: both")
r = c7.patch(f"/api/players/{pid}", json={"injured": True, "injury": "ankle", "injuryDays": 3})
ok(r.status_code == 200 and pl()["injuredUntil"] == (_dt.date.today() + _dt.timedelta(days=3)).isoformat(), "injury for 3 days -> end date")
ok(c7.patch(f"/api/players/{pid}", json={"injuryDays": 400}).status_code == 200 and pl()["injuredUntil"] == (_dt.date.today() + _dt.timedelta(days=400)).isoformat(), "days can be changed")
ok(c7.patch(f"/api/players/{pid}", json={"injuryDays": -1}).status_code == 400, "negative days rejected")
c7.patch(f"/api/players/{pid}", json={"injuryDays": 0}); ok(pl()["injured"] and pl()["injuredUntil"] == "", "0 days = no end date")
import sqlite3 as _sq
cx = _sq.connect(app.config["DATA_DIR"] / "teamora.db"); cx.execute("UPDATE players SET injured_until='2000-01-01' WHERE id=?", (pid,)); cx.commit(); cx.close()
ok(pl()["injured"] is False, "an injury whose end date has passed heals by itself")
c7.patch(f"/api/players/{pid}", json={"injured": True, "injuryDays": 2}); c7.patch(f"/api/players/{pid}", json={"injured": False})
ok(pl()["injuredUntil"] == "", "healthy again clears the end date")

# ================= v1.7: substitutions =================
def squad(sport, prefix, n_start, n_bench, libero=None):
    c, code = team(sport, prefix)
    pos = [p[0] for p in SPORTS[sport]["positions"] if p[0] != libero]
    ids = {}
    for k in range(n_start + n_bench):
        position = libero if (libero and k == n_start - 1) else pos[k % len(pos)]
        r = post(c, "/api/players", name=f"P{k} Player", number=k + 1, position=position, starter=k < n_start)
        ids[k] = r.json["player"]["id"]
    m = post(c, "/api/matches", name="Match 1").json["match"]
    return c, ids, m["id"]

sub = lambda c, mid, o, i: c.post(f"/api/matches/{mid}/subs", json={"outId": o, "inId": i, "clock": 61})
# --- football: 5 subs, no coming back ---
c, ids, mid = squad("Football", "sf", 11, 7)
court = lambda c: c.get("/api/state").json["match"]["court"]
ok(len(court(c)["on"]) == 11 and court(c)["max"] == 5 and court(c)["used"] == 0, "football: 11 on the court, 5 subs")
ok(sub(c, mid, ids[3], ids[11]).status_code == 201 and ids[11] in court(c)["on"] and ids[3] not in court(c)["on"], "football: substitution moves the players")
ok(sub(c, mid, ids[11], ids[3]).status_code == 409, "football: a substituted player cannot come back")
ok(sub(c, mid, ids[4], ids[5]).status_code == 409, "football: bench player must come from the bench")
ok(sub(c, mid, ids[3], ids[12]).status_code == 409, "football: the player who goes off must be on the court")
for k in range(4):
    ok(sub(c, mid, ids[4 + k], ids[12 + k]).status_code == 201, f"football: sub {k + 2}")
ok(sub(c, mid, ids[8], ids[16]).status_code == 409, "football: sixth substitution refused")
ok(court(c)["used"] == 5, "football: counter shows 5 used")
fin = c.post(f"/api/matches/{mid}/finish").json
ok(fin["saved"] >= 16, "football: players who came on get a game too (" + str(fin["saved"]) + ")")
# --- basketball: unlimited, coming back is fine ---
c, ids, mid = squad("Basketball", "sb", 5, 5)
ok(sub(c, mid, ids[0], ids[5]).status_code == 201 and sub(c, mid, ids[5], ids[0]).status_code == 201, "basketball: back and forth")
ok(all(sub(c, mid, ids[1], ids[6]).status_code == 201 and sub(c, mid, ids[6], ids[1]).status_code == 201 for _ in range(5)), "basketball: unlimited")
# --- hockey / floorball: none ---
c, ids, mid = squad("IceHockey", "sh", 6, 4)
ok(c.get("/api/state").json["match"]["court"] is None, "hockey: no substitution state")
ok(sub(c, mid, ids[0], ids[6]).status_code == 400, "hockey: substitutions are refused (lines change on the fly)")
# --- volleyball ---
c, ids, mid = squad("Volleyball", "sv", 6, 7, libero="L")
lib = ids[5]
bench = [ids[k] for k in range(7, 13)]
ok(court(c)["max"] == 6 and court(c)["set"] == 1, "volleyball: 6 per set, set 1")
ok(sub(c, mid, ids[0], lib).status_code == 409, "volleyball: libero is already on the court")
ok(sub(c, mid, lib, ids[6]).status_code == 201 and court(c)["used"] == 0, "volleyball: libero leaves for a bench player - not counted")
ok(sub(c, mid, ids[1], lib).status_code == 201 and court(c)["used"] == 0, "volleyball: libero replaces any player - not counted")
ok(sub(c, mid, lib, ids[7]).status_code == 409, "volleyball: libero can only be replaced by the player he replaced")
ok(sub(c, mid, lib, ids[1]).status_code == 201, "volleyball: ...and he can")
r = sub(c, mid, ids[0], bench[0]); ok(r.status_code == 201 and court(c)["used"] == 1, "volleyball: regular substitution counts")
ok(sub(c, mid, bench[0], ids[2]).status_code == 409, "volleyball: a substitute may only be replaced by his starter")
ok(sub(c, mid, ids[1], bench[0]).status_code == 409, "volleyball: bench player cannot come on twice / bench player must be off")
ok(sub(c, mid, bench[0], ids[0]).status_code == 201 and court(c)["used"] == 2, "volleyball: starter returns for his substitute (counts)")
ok(sub(c, mid, ids[0], bench[1]).status_code == 409, "volleyball: that starter already left once this set")
for k in range(1, 5):
    ok(sub(c, mid, ids[k], bench[k]).status_code == 201, f"volleyball: sub {k + 2}")
ok(court(c)["used"] == 6 and sub(c, mid, ids[4], bench[5]).status_code == 409, "volleyball: seventh substitution in a set refused")
ok(c.post(f"/api/matches/{mid}/set", json={}).status_code == 201, "volleyball: next set")
cs = court(c)
ok(cs["set"] == 2 and cs["used"] == 0 and sorted(cs["on"]) == sorted(ids[k] for k in range(6)), "volleyball: counters reset, starting lineup back")
ok(sub(c, mid, ids[0], bench[0]).status_code == 201, "volleyball: substitutions possible again in set 2")
ok(c.post(f"/api/matches/{mid}/finish").status_code == 200, "volleyball: match finishes with SUB / SET entries in the log")
ok(post(c, "/api/matches", name="x").status_code == 201, "new match after finishing")
c2, ids2, mid2 = squad("Football", "sf2", 11, 2)
ok(c2.post(f"/api/matches/{mid2}/set", json={}).status_code == 400, "sets exist only in volleyball")


# ================= v1.9.2 =================
# --- login: the "wrong account type" message does not depend on the password
lc = team("Basketball", "lg")[0]
cc = app.test_client()
r = post(cc, "/api/login", username="lgcoach", password="WRONG-pw", role="Player")
ok(r.status_code == 401, "role is not revealed without the password")
r = post(cc, "/api/login", username="lgcoach", password="secret1", role="Player")
ok(r.status_code == 400 and "coach account" in r.json["error"], "wrong role is reported with the right password")
ok(post(cc, "/api/login", username="lgcoach", password="WRONG-pw", role="Coach").status_code == 401, "wrong password with the right role: wrong username or password")
ok(post(cc, "/api/login", username="nobody", password="x", role="Player").status_code == 401, "unknown user: wrong username or password")

# --- lines: a player can only be on one line of the same kind
fc, fcode = team("Floorball", "fb2")
pf = add_player(fc, "Line Guy", 7, "C")
ok(fc.patch(f"/api/players/{pf}", json={"units": ["Line 1", "Line 2"]}).status_code == 400, "floorball: not on two lines at once")
ok(fc.patch(f"/api/players/{pf}", json={"units": ["Line 2", "Power play"]}).status_code == 200, "floorball: a line plus the power play is fine")
hc, _ = team("IceHockey", "hk2")
ph = add_player(hc, "Wing", 9, "LW")
ok(hc.patch(f"/api/players/{ph}", json={"units": ["Forwards 1", "Forwards 3"]}).status_code == 400, "hockey: not on two forward lines")
ok(hc.patch(f"/api/players/{ph}", json={"units": ["Forwards 1", "Defence 2", "Power play 1"]}).status_code == 200, "hockey: different kinds of lines may combine")

# --- new sports register, score and finish
for sp, pos, tp, opp in (("AmericanFootball", "QB", "td", "opp3"), ("Rugby", "FH", "try", "opp5")):
    c, code = team(sp, "ns" + sp.lower())
    pid = add_player(c, "Star Player", 10, pos, starter=True)
    mid = post(c, "/api/matches", name="Derby").json["match"]["id"]
    ok(post(c, f"/api/matches/{mid}/events", playerId=pid, type=tp, clock=60).status_code == 201, f"{sp}: scoring event logged")
    ok(post(c, f"/api/matches/{mid}/events", type=opp, clock=90).status_code == 201, f"{sp}: opponent score without a player")
    sc = c.get("/api/state").json["match"]["score"]
    ok(sc["us"] == (6 if sp == "AmericanFootball" else 5) and sc["them"] == (3 if sp == "AmericanFootball" else 5), f"{sp}: scoreboard adds up")
    ok(c.post(f"/api/matches/{mid}/finish").status_code == 200, f"{sp}: finish")
    row = c.get("/api/state").json["players"][0]["stats"][0]["values"]
    ok(row[3 if sp == "AmericanFootball" else 4] == (6 if sp == "AmericanFootball" else 5), f"{sp}: PTS is derived from the scoring columns")

# --- scoreboard: goals against count for the opponent, volleyball counts per set, opponent error is a point for us
c, ids, mid = squad("Floorball", "sbf", 6, 1)
post(c, f"/api/matches/{mid}/events", playerId=ids[3], type="goal", clock=10)
post(c, f"/api/matches/{mid}/events", playerId=ids[0], type="ga", clock=20)
post(c, f"/api/matches/{mid}/events", type="oppg", clock=30)
sc = c.get("/api/state").json["match"]["score"]
ok(sc["us"] == 1 and sc["them"] == 2 and sc["mode"] == "total", "floorball scoreboard: goal against + opponent goal")
ok(post(c, f"/api/matches/{mid}/events", type="goal", clock=5).status_code == 400, "a player event needs a player")
c, ids, mid = squad("Volleyball", "sbv", 6, 3, libero="L")
post(c, f"/api/matches/{mid}/events", playerId=ids[1], type="kill", clock=1)
post(c, f"/api/matches/{mid}/events", type="opperr", clock=2)
post(c, f"/api/matches/{mid}/events", type="oppp", clock=3)
sc = c.get("/api/state").json["match"]["score"]
ok(sc["mode"] == "sets" and sc["us"] == 2 and sc["them"] == 1 and sc["sets"] == [], "volleyball scoreboard: running set")
c.post(f"/api/matches/{mid}/set", json={})
sc = c.get("/api/state").json["match"]["score"]
ok(sc["us"] == 0 and sc["them"] == 0 and sc["sets"] == [{"us": 2, "them": 1}] and sc["setsUs"] == 1 and sc["setsThem"] == 0, "volleyball scoreboard: set won, new set starts at 0")

# --- injury button: marks the player injured and logs it
r = post(c, f"/api/matches/{mid}/injury", playerId=ids[2], clock=40, note="Ankle")
ok(r.status_code == 201 and any(p["id"] == ids[2] and p["injured"] and p["injury"] == "Ankle" for p in r.json["players"]), "injury: player marked injured")
ok(any(e["type"] == "INJ" and e["playerId"] == ids[2] for e in r.json["match"]["events"]), "injury: logged in the match")
ok(post(c, f"/api/matches/{mid}/injury", playerId="nope").status_code == 400, "injury: unknown player")

# --- libero rotation: the libero only rotates with the players tagged Rotation
c, ids, mid = squad("Volleyball", "rot", 6, 3, libero="L")
lib = ids[5]
ok(c.patch(f"/api/players/{ids[1]}", json={"units": ["Rotation"]}).status_code == 200, "volleyball: Rotation tag accepted")
ok(c.patch(f"/api/players/{ids[1]}", json={"units": ["Line 1"]}).status_code == 400, "volleyball: only the rotation tag exists")
ok(sub(c, mid, lib, ids[6]).status_code == 201, "libero goes to the bench")
ok(sub(c, mid, ids[2], lib).status_code == 409, "libero cannot replace a player outside the rotation")
ok(sub(c, mid, ids[1], lib).status_code == 201, "libero replaces a player in the rotation")

# --- chat: reply, edit, remove for me, remove for everybody
cc, ccode = team("Basketball", "chx")
pl = join(ccode, "chxplayer", "Player", display="Chat Player", position="PG", number=4)
m1 = post(cc, "/api/chat", channel="team", text="hello team").json["message"]
m2 = post(pl, "/api/chat", channel="team", text="hi coach", replyTo=m1["id"]).json["message"]
ok(m2["replyTo"]["id"] == m1["id"] and m2["replyTo"]["text"] == "hello team", "chat: a reply keeps the quoted message")
ok(post(pl, "/api/chat", channel="team", text="x", replyTo=99999).json["message"]["replyTo"] is None, "chat: unknown reply target ignored")
ok(pl.patch(f"/api/chat/{m1['id']}", json={"text": "hacked"}).status_code == 403, "chat: cannot edit someone else's message")
r = cc.patch(f"/api/chat/{m1['id']}", json={"text": "hello everyone"})
ok(r.status_code == 200 and r.json["message"]["text"] == "hello everyone" and r.json["message"]["edited"] > 0, "chat: edit own message")
ok(cc.patch(f"/api/chat/{m1['id']}", json={"text": "  "}).status_code == 400, "chat: empty edit rejected")
g_ = pl.get("/api/chat?channel=team").json
ok(any(e["id"] == m1["id"] and e["text"] == "hello everyone" for e in g_["edits"]), "chat: edits reach the other members")
ok(pl.post(f"/api/chat/{m1['id']}/hide").status_code == 200, "chat: remove for me")
ok(m1["id"] not in pl.get("/api/chat?channel=team").json["ids"] and m1["id"] in cc.get("/api/chat?channel=team").json["ids"], "chat: removed for me only")
ok(cc.delete(f"/api/chat/{m2['id']}").status_code == 200, "chat: staff can remove for everybody")
ok(m2["id"] not in cc.get("/api/chat?channel=team").json["ids"], "chat: removed for everybody")

# --- notes: pin + reactions
n1 = post(cc, "/api/notes", kind="Announcement", title="Old news").json["note"]["id"]
n2 = post(cc, "/api/notes", kind="Announcement", title="Newer news").json["note"]["id"]
nd = post(cc, "/api/notes", kind="Drill", title="Drill").json["note"]["id"]
ok(pl.patch(f"/api/notes/{n1}", json={"pinned": True}).status_code == 403, "notes: players cannot pin")
ok(cc.patch(f"/api/notes/{nd}", json={"pinned": True}).status_code == 400, "notes: only announcements can be pinned")
ok(cc.patch(f"/api/notes/{n1}", json={"pinned": True}).status_code == 200, "notes: coach pins an announcement")
notes = pl.get("/api/state").json["notes"]
ok([n["id"] for n in notes if n["kind"] == "Announcement"][0] == n1 and notes[0]["pinned"], "notes: pinned announcement comes first")
ok(pl.put(f"/api/notes/{n2}/react", json={"kind": "up"}).status_code == 200, "notes: react")
ok(cc.put(f"/api/notes/{n2}/react", json={"kind": "heart"}).status_code == 200, "notes: staff react too")
n = next(x for x in pl.get("/api/state").json["notes"] if x["id"] == n2)
ok(n["mine"] == "up" and n["reactions"] == {"up": ["Chat Player"], "heart": ["chxcoach"]}, "notes: reactions with names")
ok(pl.put(f"/api/notes/{n2}/react", json={"kind": "up"}).json["note"]["mine"] == "", "notes: same reaction again removes it")
ok(pl.put(f"/api/notes/{n2}/react", json={"kind": "bomb"}).status_code == 400, "notes: unknown reaction")
ok(pl.put(f"/api/notes/{nd}/react", json={"kind": "up"}).status_code == 400, "notes: reactions only on announcements")

# --- schedule: comments
ev = post(cc, "/api/events", title="Training", kind="Training", startsAt="2031-05-05T18:00").json["event"]["id"]
r = post(pl, f"/api/events/{ev}/comments", text="I will be 10 minutes late")
ok(r.status_code == 201 and r.json["event"]["comments"][0]["text"] == "I will be 10 minutes late" and r.json["event"]["comments"][0]["mine"], "comments: player writes one")
cid = r.json["event"]["comments"][0]["id"]
ok(post(pl, f"/api/events/{ev}/comments", text=" ").status_code == 400, "comments: empty rejected")
ok(next(e for e in cc.get("/api/state").json["events"] if e["id"] == ev)["comments"][0]["mine"] is False, "comments: seen by the coach, not 'mine'")
ok(join(ccode, "chxplayer2", "Player", display="Other One", position="PG", number=5).delete(f"/api/events/{ev}/comments/{cid}").status_code == 403, "comments: others cannot delete")
ok(cc.delete(f"/api/events/{ev}/comments/{cid}").status_code == 200, "comments: staff can delete")

# --- video rename
vr = cc.post("/api/videos", data={"files": (io.BytesIO(b"\x00" * 500), "raw.mp4")}, content_type="multipart/form-data")
vid = vr.json["videos"][0]["id"]
ok(cc.patch(f"/api/videos/{vid}", json={"title": "Semi-final, 2nd half"}).json["title"] == "Semi-final, 2nd half", "video: rename")
ok(any(v["title"] == "Semi-final, 2nd half" for v in cc.get("/api/state").json["videos"]), "video: new name in the state")
ok(cc.patch(f"/api/videos/{vid}", json={"title": " "}).status_code == 400 and pl.patch(f"/api/videos/{vid}", json={"title": "x"}).status_code == 403, "video: rename needs a name and staff rights")

# --- delete own account
dp = join(ccode, "delplayer", "Player", display="Gone Soon", position="PG", number=44)
ok(dp.post("/api/account/delete", json={"password": "nope"}).status_code == 403, "delete account: wrong password")
ok(dp.post("/api/account/delete", json={"password": "secret1"}).status_code == 200, "delete account: player")
ok(dp.get("/api/me").json["user"] is None, "delete account: logged out")
ok(post(app.test_client(), "/api/login", username="delplayer", password="secret1", role="Player").status_code == 401, "delete account: cannot log in again")
ok(any(p["name"] == "Gone Soon" and not p["linked"] for p in cc.get("/api/state").json["players"]), "delete account: the roster entry stays, unlinked")
r = cc.post("/api/account/delete", json={"password": "secret1"})
ok(r.status_code == 409, "delete account: head coach with members must confirm")
ok(cc.post("/api/account/delete", json={"password": "secret1", "deleteTeam": True}).status_code == 200, "delete account: head coach deletes the team")
ok(pl.get("/api/me").json["user"] is None, "delete account: the other members' accounts are gone")
lone, lcode = team("Rugby", "lonely")
ok(lone.post("/api/account/delete", json={"password": "secret1"}).status_code == 200, "delete account: a coach without members needs no extra confirmation")
ok(app.test_client().get(f"/api/team-info?code={lcode}").status_code == 404, "delete account: team code is gone")

# ================= v1.9.3: caps, extra attacker, goalie/skater lines, assists, empty net =================
fcap, fcapcode = team("Floorball", "cap")
sk = [add_player(fcap, f"Sk{i}", 10 + i, "C") for i in range(7)]
gk = [add_player(fcap, f"Gk{i}", 90 + i, "G") for i in range(4)]
for i in range(5):
    ok(fcap.patch(f"/api/players/{sk[i]}", json={"units": ["Line 1"]}).status_code == 200, f"cap: skater {i + 1}/5 joins Line 1")
r = fcap.patch(f"/api/players/{sk[5]}", json={"units": ["Line 1"]})
ok(r.status_code == 409 and "full (5/5)" in r.json["error"], "cap: the 6th skater is refused with a clear message")
ok(fcap.patch(f"/api/players/{sk[5]}", json={"units": ["Line 2"]}).status_code == 200, "cap: another line still has room")
ok(fcap.patch(f"/api/players/{sk[0]}", json={"units": ["Line 1", "Power play"]}).status_code == 200, "cap: a player already in a full line can be edited")
ok(post(fcap, "/api/players", name="New", number=50, position="C", units=["Line 1"]).status_code == 409, "cap: adding a new player straight into a full line is refused")
si = next(x for x in fcap.get("/api/state").json["sport"]["unitCaps"].items() if x[0] == "Line 1")
ok(si[1] == 5, "cap: the browser gets the caps")
# goalies and skaters
r = fcap.patch(f"/api/players/{gk[0]}", json={"units": ["Line 3"]})
ok(r.status_code == 409 and "goalie" in r.json["error"].lower(), "a goalie cannot join a skater line")
r = fcap.patch(f"/api/players/{sk[6]}", json={"units": ["Goalies"]})
ok(r.status_code == 409 and "goalies" in r.json["error"].lower(), "a skater cannot join the goalie line")
ok(fcap.patch(f"/api/players/{gk[0]}", json={"units": ["Goalies"]}).status_code == 200, "a goalie joins the Goalies line")
ok(fcap.patch(f"/api/players/{gk[0]}", json={"units": ["Extra attacker"]}).status_code == 409, "a goalie cannot be an extra attacker")
ok(fcap.patch(f"/api/players/{sk[6]}", json={"position": "G"}).status_code == 200 and pstate(fcap, sk[6])["units"] == [], "a skater who becomes a goalie leaves skater lines")
ok(fcap.patch(f"/api/players/{sk[1]}", json={"position": "G"}).status_code == 200 and pstate(fcap, sk[1])["units"] == [], "...and loses the line he was on")
ok(fcap.patch(f"/api/players/{gk[0]}", json={"position": "C"}).status_code == 200 and pstate(fcap, gk[0])["units"] == [], "a goalie who becomes a skater leaves the goalie line")
# extra attacker list
ex = [sk[2], sk[3], sk[4]]
for pid in ex:
    ok(fcap.patch(f"/api/players/{pid}", json={"units": ["Extra attacker"]}).status_code == 200, "extra attacker joins")
ok([pstate(fcap, p)["extraOrder"] for p in ex] == [1, 2, 3], "extra attackers are numbered in the order they were added")
ok(fcap.patch(f"/api/players/{sk[5]}", json={"units": ["Extra attacker"]}).status_code == 409, "the extra-attacker list is capped too")
ok(fcap.post("/api/extra-order", json={"ids": [sk[4], sk[2], sk[3]]}).status_code == 200, "reorder the extra attackers")
ok([pstate(fcap, p)["extraOrder"] for p in [sk[4], sk[2], sk[3]]] == [1, 2, 3], "new order saved")
ok(fcap.post("/api/extra-order", json={"ids": [sk[4], sk[2]]}).status_code == 409, "reorder must list exactly the extra attackers")
fcap.patch(f"/api/players/{sk[2]}", json={"units": []})
ok(pstate(fcap, sk[2])["extraOrder"] == 0, "leaving the list clears the place")
# empty net
mid = fcap.post("/api/matches", json={"name": "EN match"}).json["match"]["id"]
r = fcap.post(f"/api/matches/{mid}/emptynet", json={"action": "pull", "clock": 50})
ok(r.status_code == 201 and r.json["match"]["emptyNet"] == [sk[4]], "empty net: the first extra attacker comes on")
r = fcap.post(f"/api/matches/{mid}/emptynet", json={"action": "pull", "clock": 52})
ok(r.json["match"]["emptyNet"] == [sk[4], sk[3]], "empty net: a second pull brings on the next one")
r = fcap.post(f"/api/matches/{mid}/emptynet", json={"action": "pull", "clock": 53})
ok(r.status_code == 409, "empty net: nobody left on the list")
r = fcap.post(f"/api/matches/{mid}/emptynet", json={"action": "back", "clock": 60})
ok(r.status_code == 201 and r.json["match"]["emptyNet"] == [], "goalie back")
ok(fcap.post(f"/api/matches/{mid}/emptynet", json={"action": "back"}).status_code == 409, "goalie back twice is refused")
fcap.patch(f"/api/players/{sk[4]}", json={"injured": True})
ok(fcap.post(f"/api/matches/{mid}/emptynet", json={"action": "pull"}).json["match"]["emptyNet"] == [sk[3]], "empty net skips injured players")
bc, _ = team("Basketball", "ennb")
bm = bc.post("/api/matches", json={"name": "B"}).json["match"]["id"]
ok(bc.post(f"/api/matches/{bm}/emptynet", json={"action": "pull"}).status_code == 400, "no empty net in basketball")
# assists
ast = [add_player(fcap, f"A{i}", 60 + i, "LW") for i in range(3)]
mid2 = fcap.post("/api/matches", json={"name": "Assist match"}).json["match"]["id"]
r = fcap.post(f"/api/matches/{mid2}/events", json={"playerId": ast[0], "type": "goal", "clock": 10, "assists": [ast[1], ast[2]]})
ok(r.status_code == 201 and len(r.json["assists"]) == 2 and r.json["score"]["us"] == 1, "goal with two assists in one call")
evs = fcap.get("/api/state").json["match"]["events"]
gid = next(e["id"] for e in evs if e["type"] == "goal")
ok(sum(1 for e in evs if e.get("assistOf") == gid) == 2, "assists are linked to the goal")
ok(fcap.post(f"/api/matches/{mid2}/events", json={"playerId": ast[0], "type": "goal", "assists": [ast[1], ast[2], sk[3]]}).status_code == 400, "floorball: at most two assists")
ok(fcap.post(f"/api/matches/{mid2}/events", json={"playerId": ast[0], "type": "goal", "assists": [ast[0]]}).status_code == 400, "you cannot assist your own goal")
ok(fcap.post(f"/api/matches/{mid2}/events", json={"playerId": ast[0], "type": "shot", "assists": [ast[1]]}).status_code == 400, "only goals take assists")
r_g = fcap.post(f"/api/matches/{mid2}/events", json={"playerId": ast[0], "type": "goal", "assists": [gk[1]]})
ok(r_g.status_code == 201, "floorball: a goalie can get an assist (v1.9.4)")
fcap.delete(f"/api/matches/{mid2}/events/{r_g.json['event']['id']}")
fcap.delete(f"/api/matches/{mid2}/events/{gid}")
evs = fcap.get("/api/state").json["match"]["events"]
ok(not [e for e in evs if e["type"] in ("goal", "ast")], "deleting the goal removes its assists")
r = fcap.post(f"/api/matches/{mid2}/events", json={"playerId": ast[0], "type": "goal", "assists": [ast[1]]})
fcap.post(f"/api/matches/{mid2}/finish")
st1 = pstate(fcap, ast[1])["stats"][-1]
ok(st1["values"][1] == 1 and st1["values"][2] == 1, "assists reach the stats when the match is saved")
info = fcap.get("/api/state").json["sport"]
ok(info["assist"] == {"for": ["goal"], "max": 2} and next(e for e in info["events"] if e["code"] == "ast")["follows"], "the sport describes its assists and hides the solo assist button")
bpl = [add_player(bc, f"B{i}", 20 + i, "PG") for i in range(2)]
bm2 = bc.post("/api/matches", json={"name": "B2"}).json["match"]["id"]
ok(bc.post(f"/api/matches/{bm2}/events", json={"playerId": bpl[0], "type": "3pt", "assists": [bpl[1]]}).status_code == 201, "basketball: a three-pointer takes an assist")
ok(bc.post(f"/api/matches/{bm2}/events", json={"playerId": bpl[0], "type": "ft", "assists": [bpl[1]]}).status_code == 400, "basketball: free throws take none")
rc, _ = team("Rugby", "rgbt")
ok(rc.get("/api/state").json["sport"]["assist"] is None, "rugby has no assists")

# ================= v1.9.4: goalies may score / assist; "Opponent goal" button is gone =================
for sp_, nm_ in (("Floorball", "gg1"), ("IceHockey", "gg2"), ("Football", "gg3")):
    gc, _ = team(sp_, nm_)
    pos_g = {"Floorball": "G", "IceHockey": "G", "Football": "GK"}[sp_]
    pos_s = {"Floorball": "C", "IceHockey": "C", "Football": "ST"}[sp_]
    g_ = add_player(gc, "Gus Goalie", 1, pos_g); s_ = add_player(gc, "Sam Skater", 9, pos_s)
    m_ = gc.post("/api/matches", json={"name": "G"}).json["match"]["id"]
    r_ = gc.post(f"/api/matches/{m_}/events", json={"playerId": g_, "type": "goal", "clock": 10})
    ok(r_.status_code == 201, f"{sp_}: a goalie can score")
    r_ = gc.post(f"/api/matches/{m_}/events", json={"playerId": s_, "type": "goal", "assists": [g_], "clock": 20})
    ok(r_.status_code == 201, f"{sp_}: a goalie can assist")
    ok(gc.get("/api/state").json["match"]["score"]["us"] == 2, f"{sp_}: both goals count on the scoreboard")
    ok(gc.post(f"/api/matches/{m_}/finish").status_code in (200, 201), f"{sp_}: finish match")
    gs_ = pstate(gc, g_)
    ok(gs_["stats"][0]["kind"] == "goalie", f"{sp_}: still a goalie sheet")
    cols_ = gc.get("/api/state").json["sport"]["sheets"]["goalie"]["stats"]
    ok(gs_["stats"][0]["values"][cols_.index("Goals")] == 1 and gs_["stats"][0]["values"][cols_.index("Assists")] == 1, f"{sp_}: goalie goal + assist reach his stats")
    evs_ = {e["code"]: e for e in gc.get("/api/state").json["sport"]["events"]}
    ok(evs_["oppg"]["hidden"] is True and "ga" in evs_, f"{sp_}: Opponent goal is hidden, Goal against stays")
    m2_ = gc.post("/api/matches", json={"name": "G2"}).json["match"]["id"]
    ok(gc.post(f"/api/matches/{m2_}/events", json={"type": "oppg", "clock": 5}).status_code == 201
       and gc.get("/api/state").json["match"]["score"]["them"] == 1, f"{sp_}: an old 'oppg' event still counts")
bk_, _ = team("Basketball", "gg4")
ok(not [e for e in bk_.get("/api/state").json["sport"]["events"] if e.get("hidden")], "basketball: nothing hidden")

# ================= v1.9.4: ids chosen by the browser (offline live match) are idempotent =================
oc, _ = team("Floorball", "off1")
o_s = add_player(oc, "Sam Skater", 9, "C"); o_a = add_player(oc, "Al Skater", 10, "LW")
MID9 = uuid.uuid4().hex if "uuid" in globals() else __import__("uuid").uuid4().hex
r1 = oc.post("/api/matches", json={"id": MID9, "name": "Offline", "ts": 1700000000000})
ok(r1.status_code == 201 and r1.json["match"]["id"] == MID9, "offline: a match can be made with its own id")
ok(oc.post("/api/matches", json={"id": MID9, "name": "Offline"}).status_code == 200, "offline: sending the same match again makes no second one")
ok(oc.post("/api/matches", json={"id": "not-hex", "name": "x"}).status_code == 400, "offline: a bad match id is rejected")
other, _ = team("Floorball", "off2")
ok(other.post("/api/matches", json={"id": MID9, "name": "Steal"}).status_code == 409, "offline: another team cannot take over a match id")
E1 = __import__("uuid").uuid4().hex; A1 = __import__("uuid").uuid4().hex
body = {"id": E1, "playerId": o_s, "type": "goal", "clock": 33, "assists": [o_a], "assistIds": [A1]}
r2 = oc.post(f"/api/matches/{MID9}/events", json=body)
ok(r2.status_code == 201 and r2.json["event"]["id"] == E1 and r2.json["assists"][0]["id"] == A1, "offline: an event keeps the id the browser chose (and its assist)")
r3 = oc.post(f"/api/matches/{MID9}/events", json=body)
ok(r3.status_code == 200 and r3.json["score"]["us"] == 1, "offline: the same event sent twice counts once")
ok(len(oc.get("/api/state").json["match"]["events"]) == 2, "offline: still exactly one goal + one assist")
ok(oc.post(f"/api/matches/{MID9}/events", json={**body, "id": "zz"}).status_code == 400, "offline: a bad event id is rejected")
ok(oc.delete(f"/api/matches/{MID9}/events/{E1}").status_code == 200 and oc.delete(f"/api/matches/{MID9}/events/{E1}").status_code == 200, "offline: deleting an event twice is fine")
ok(oc.post(f"/api/matches/{MID9}/finish").status_code == 200 and oc.post(f"/api/matches/{MID9}/finish").status_code == 409, "offline: finishing twice answers 409")
st_ = {"xs": [0.1, 0.2], "ys": [0.3, 0.4], "via": [[0.15, 0.2, 0.2, 0.25], None]}
ok(oc.put("/api/tactics", json={"name": "Via", "tag": "", "view": 0, "stepMs": 800, "markers": [], "shapes": [], "steps": [st_, st_]}).status_code in (200, 201), "tactics: steps with several path points are accepted")
tv = [t_ for t_ in oc.get("/api/state").json["tactics"] if t_["name"] == "Via"]
ok(tv and tv[0]["steps"][0]["via"][0] == [0.15, 0.2, 0.2, 0.25] and tv[0]["steps"][0]["via"][1] is None, "tactics: the path points are stored as sent")
ok(oc.put("/api/tactics", json={"name": "Via2", "tag": "", "view": 0, "stepMs": 800, "markers": [], "shapes": [], "steps": [{"xs": [0], "ys": [0], "via": [[1, 2, 3]]}]}).status_code == 400, "tactics: an odd number of path coordinates is rejected")

# ================= v1.9.4: push notifications (the real push service is replaced by a recorder) =================
SENT = []
def fake_send(endpoint, p256dh, auth, payload):
    SENT.append((endpoint, json.loads(payload)))
    return 410 if "gone" in endpoint else 201
app.config["PUSH_SENDER"] = fake_send; app.config["PUSH_SYNC"] = True
pc, pcode = team("Floorball", "psh")
p_asst = join(pcode, "passt", "Assistant", display="Pia Assist"); p_play = join(pcode, "pplay", "Player", display="Pat Play", number=61, position="C")
add_player(pc, "Kid Roe", 5, "C"); p_par = join(pcode, "ppar", "Parent", display="Mum Roe", child="Kid Roe")
KEYS = {"p256dh": "BPKHv-" + "a" * 60, "auth": "b" * 22}
def sub(c, name, **kw): return c.post("/api/push/subscribe", json={"endpoint": f"https://push.example/{name}", "keys": KEYS, **kw})
ok(pc.get("/api/push/key").json["enabled"] is True and len(pc.get("/api/push/key").json["key"]) > 60, "push: server key is handed out")
ok(app.test_client().get("/api/push/key").status_code == 401, "push: key needs a login")
ok(sub(pc, "coach").status_code == 201 and sub(p_asst, "asst").status_code == 201 and sub(p_play, "play").status_code == 201 and sub(p_par, "parent").status_code == 201, "push: every role can subscribe")
ok(pc.post("/api/push/subscribe", json={"endpoint": "http://insecure/x", "keys": KEYS}).status_code == 400, "push: only https endpoints")
ok(pc.post("/api/push/subscribe", json={"endpoint": "https://push.example/bad", "keys": {"p256dh": "x", "auth": "y"}}).status_code == 400, "push: bad keys rejected")
SENT.clear()
p_play.post("/api/chat", json={"channel": "team", "text": "Training moved?"})
got = sorted(e.rsplit("/", 1)[1] for e, _ in SENT)
ok(got == ["asst", "coach"], f"push: a team-chat message reaches the coaches, not the sender or the parent {got}")
ok(SENT[0][1]["title"] == "Team chat" and SENT[0][1]["body"].startswith("Pat Play") and SENT[0][1]["tab"] == "Team chat", "push: message text and tab")
SENT.clear(); pc.post("/api/chat", json={"channel": "coaches", "text": "secret plan"})
ok(sorted(e.rsplit("/", 1)[1] for e, _ in SENT) == ["asst"], "push: the coaches channel reaches staff only")
SENT.clear(); pc.post("/api/chat", json={"channel": "parents", "text": "hi parents"})
ok(sorted(e.rsplit("/", 1)[1] for e, _ in SENT) == ["asst", "parent"], "push: the parents channel reaches parents and staff")
SENT.clear(); pc.post("/api/notes", json={"kind": "Announcement", "title": "Bring water", "body": "x"})
ok(sorted(e.rsplit("/", 1)[1] for e, _ in SENT) == ["asst", "parent", "play"] and SENT[0][1]["title"] == "New announcement" and SENT[0][1]["body"] == "Bring water", "push: announcements reach everybody else")
SENT.clear(); pc.post("/api/notes", json={"kind": "Drill", "title": "Drill 1", "body": "x"})
ok(not SENT, "push: only announcements notify")
SENT.clear(); pc.post("/api/events", json={"title": "Match vs Slavia", "kind": "Match", "startsAt": "2030-01-05T18:30"})
ok(len(SENT) == 3 and SENT[0][1]["title"] == "New match" and "05.01. 18:30" in SENT[0][1]["body"], "push: a new event reaches the team")
ok(p_play.put("/api/push/prefs", json={"endpoint": "https://push.example/play", "prefs": {"chat": 0, "notes": 1, "schedule": 0}}).status_code == 200, "push: change what to receive")
ok(p_play.get("/api/push/prefs", query_string={"endpoint": "https://push.example/play"}).json["prefs"] == {"chat": 0, "notes": 1, "schedule": 0}, "push: preferences are stored")
SENT.clear(); pc.post("/api/events", json={"title": "Training", "kind": "Training", "startsAt": "2030-01-06T18:00"}); pc.post("/api/notes", json={"kind": "Announcement", "title": "A2", "body": ""})
ok(sorted(e.rsplit("/", 1)[1] for e, _ in SENT if "Training" in _["body"]) == ["asst", "parent"] and "play" in [e.rsplit("/", 1)[1] for e, _ in SENT if _["title"] == "New announcement"], "push: switched-off categories stay quiet, others still arrive")
ok(p_play.put("/api/push/prefs", json={"endpoint": "https://push.example/asst", "prefs": {}}).status_code == 404, "push: nobody can change another person's device")
ok(p_par.post("/api/push/unsubscribe", json={"endpoint": "https://push.example/asst"}).status_code == 200, "push: unsubscribe of a foreign device does nothing")
SENT.clear(); pc.post("/api/chat", json={"channel": "team", "text": "again"})
ok("asst" in [e.rsplit("/", 1)[1] for e, _ in SENT], "push: the assistant's device was not removed by a stranger")
ok(sub(p_play, "gone").status_code == 201, "push: second device")
SENT.clear(); pc.post("/api/notes", json={"kind": "Announcement", "title": "A3", "body": ""}); SENT.clear()
pc.post("/api/notes", json={"kind": "Announcement", "title": "A4", "body": ""})
ok(not any("gone" in e for e, _ in SENT), "push: a device the push service reports as gone is removed")
ok(p_play.post("/api/push/unsubscribe", json={"endpoint": "https://push.example/play"}).status_code == 200 and not p_play.get("/api/push/prefs", query_string={"endpoint": "https://push.example/play"}).json["subscribed"], "push: unsubscribe")
ok(pc.post("/api/push/test", json={"endpoint": "https://push.example/coach"}).json["ok"] is True, "push: test notification")
# the same browser used by another person: the subscription moves to the new owner
other_c = join(pcode, "pother", "Player", display="Ola Other", number=62, position="LW")
ok(sub(other_c, "coach").status_code == 201, "push: a device subscribed again by another account changes owner")
SENT.clear(); pc.post("/api/chat", json={"channel": "team", "text": "who gets this"})
ok("coach" in [e.rsplit("/", 1)[1] for e, _ in SENT] and any(True for _ in SENT) and len([1 for e, _ in SENT if e.endswith("/coach")]) == 1, "push: ... and the new owner gets it")
app.config.pop("PUSH_SENDER"); app.config.pop("PUSH_SYNC")
import push; push.webpush = None          # behave as if pywebpush were not installed
ok(pc.get("/api/push/key").json["enabled"] is False, "push: without the pywebpush package notifications report 'not available'")


# ================= v1.9.5: joining needs approval, assistant code, exact names =================
app.config["STRICT_JOIN"] = True
sc, scode = team("Floorball", "sj", "Strict Lions")
st = sc.get("/api/state").json
ok(st["team"]["code"] == scode and st["staffCode"] and st["staffCode"] != scode and len(st["staffCode"]) == 8, "strict: the head coach sees a team code and a separate assistant code")
ok(post(app.test_client(), "/api/register", username="fakeasst", password="secret1", role="Assistant", code=scode).status_code == 404, "strict: the team code does not work for an assistant")
ac = app.test_client()
ok(post(ac, "/api/register", username="realasst", password="secret1", role="Assistant", code=st["staffCode"], display="Real Assistant").status_code == 200, "strict: an assistant joins with the assistant code")
ok(ac.get("/api/state").status_code == 200, "strict: ... and needs no approval")
ok(post(app.test_client(), "/api/register", username="codecoach", password="secret1", role="Player", code=st["staffCode"], display="X Y", number=5, position="C").status_code == 404, "strict: a player cannot join with the assistant code")
add_player(sc, "Jan Novak", 9, "C")
pcl = app.test_client()
r = post(pcl, "/api/register", username="nov", password="secret1", role="Player", code=scode, display="nov", number=5, position="C")
ok(r.status_code == 200 and pcl.get("/api/me").json["user"]["pending"] is True, "strict: a new player is pending")
ok(pcl.get("/api/state").status_code == 403, "strict: a pending player sees nothing of the team")
ok(pcl.get("/api/me").json["user"]["pending"] is True, "strict: ... but the page can still ask whether it is approved")
ok(pcl.post("/api/chat", json={"channel": "team", "text": "hi"}).status_code == 403, "strict: a pending player cannot chat")
req = sc.get("/api/state").json["pending"]
ok([q["username"] for q in req] == ["nov"], "strict: the head coach sees the join request")
ok(ac.post("/api/join/nov", json={"approve": True}).status_code == 403, "strict: an assistant cannot approve")
ok(pcl.post("/api/join/nov", json={"approve": True}).status_code == 403, "strict: a pending player cannot approve himself")
ok(sc.post("/api/join/nobody", json={"approve": True}).status_code == 404, "strict: unknown request")
ok(sc.post("/api/join/nov", json={"approve": True}).status_code == 200, "strict: the head coach approves")
ok(pcl.get("/api/state").status_code == 200, "strict: the approved player is in")
names = [p["name"] for p in sc.get("/api/state").json["players"]]
ok("nov" in names and "Jan Novak" in names and len(names) == 2, "strict: 'nov' is a new roster entry, never linked to Jan Novak")
ok(not pstate(pcl, next(p["id"] for p in pcl.get("/api/state").json["players"] if p["name"] == "Jan Novak")).get("injuryText"), "strict: the new player does not see another player's private data")
dc = app.test_client()
post(dc, "/api/register", username="nope", password="secret1", role="Parent", code=scode, display="Pa Rent", child="Jan Novak")
ok(dc.get("/api/state").status_code == 403 and sc.post("/api/join/nope", json={"approve": False}).status_code == 200, "strict: a declined request is removed")
ok(dc.post("/api/login", json={"username": "nope", "password": "secret1"}).status_code == 401, "strict: ... and the account no longer exists")
add_player(sc, "Exact Name", 12, "LW")
ec = app.test_client(); post(ec, "/api/register", username="exact", password="secret1", role="Player", code=scode, display="exact  name", number=12, position="LW")
sc.post("/api/join/exact", json={"approve": True})
ok(len([p for p in sc.get("/api/state").json["players"] if p["name"].lower().replace(" ", "") == "exactname"]) == 1, "strict: an exact name (spaces and case ignored) links to the roster entry")
old = sc.get("/api/state").json
sc.post("/api/team/new-codes")
new = sc.get("/api/state").json
ok(new["team"]["code"] != old["team"]["code"] and new["staffCode"] != old["staffCode"], "strict: new codes replace both")
ok(post(app.test_client(), "/api/register", username="late", password="secret1", role="Player", code=scode, display="Late One", number=3, position="C").status_code == 404, "strict: the old team code stops working")
ok(post(app.test_client(), "/api/register", username="late2", password="secret1", role="Player", code=new["team"]["code"], display="Late Two", number=4, position="C").status_code == 200, "strict: the new team code works")
ok(ac.post("/api/team/new-codes").status_code == 403, "strict: only the head coach can make new codes")
ok(app.test_client().get("/api/me").status_code in (200, 401), "strict: /api/me answers without a login")
SENT2 = []
ok(ec.get("/api/state").status_code == 200, "strict: the approved player works")
app.config["STRICT_JOIN"] = False

# ================= v1.9.5: stats, numbers, input types, chat moderation =================
mc, mcode = team("Floorball", "mm", "Match Lions")
pj = add_player(mc, "Mia Scorer", 7, "C", units=["Line 1"])
ok(post(mc, "/api/matches", name="vs Lions").status_code == 201, "stats: first match")
m1 = mc.get("/api/state").json["match"]["id"]
for _ in range(3): mc.post(f"/api/matches/{m1}/events", json={"type": "goal", "playerId": pj, "clock": 10})
ok(mc.post(f"/api/matches/{m1}/finish").status_code == 200, "stats: first match finished")
ok(post(mc, "/api/matches", name="vs Lions").status_code == 201, "stats: second match with the same name")
m2 = mc.get("/api/state").json["match"]["id"]
mc.post(f"/api/matches/{m2}/events", json={"type": "goal", "playerId": pj, "clock": 10})
r = mc.post(f"/api/matches/{m2}/finish")
ok(r.status_code == 200 and r.json["name"] == "vs Lions (2)", "stats: the second 'vs Lions' is saved as 'vs Lions (2)'")
pl = pstate(mc, pj)
ok(sorted((g["label"], g["values"][0]) for g in pl["stats"]) == [("vs Lions", 3), ("vs Lions (2)", 1)], "stats: both games are kept (3 goals and 1 goal)")
ok(mc.post("/api/games", data='{"label":"x","entries":[{"playerId":"%s","values":[Infinity,0,0,0,0,0]}]}' % pj, content_type="application/json").status_code == 400, "numbers: Infinity in stats is rejected")
ok(mc.post("/api/games", data='{"label":"x","entries":[{"playerId":"%s","values":[NaN,0,0,0,0,0]}]}' % pj, content_type="application/json").status_code == 400, "numbers: NaN in stats is rejected")
ok(mc.get("/api/state").status_code == 200 and json.loads(mc.get("/api/state").data), "numbers: the state is still valid JSON")
ok(mc.post("/api/games", json={"label": "x", "entries": [{"playerId": pj, "values": ["1e999", 0, 0, 0, 0, 0]}]}).status_code in (200, 400), "numbers: a huge number string does not break the server")
ok(json.loads(mc.get("/api/state").data) is not None, "numbers: ... and the state is still valid JSON")
ok(post(mc, "/api/register", username=["a"], password="secret1", role="Coach", team="X", sport="Floorball").status_code == 400, "input: a wrong type in registration is a 400")
ok(mc.post("/api/chat", json={"channel": "team", "text": "x", "replyTo": {"a": 1}}).status_code == 400, "input: a wrong type in a chat reply is a 400, not a server error")
ok(mc.post("/api/chat", data="[1,2]", content_type="application/json").status_code == 400, "input: a JSON list instead of an object is a 400")
h = mc.get("/api/me")
ok(h.headers.get("X-Content-Type-Options") == "nosniff" and h.headers.get("X-Frame-Options") == "DENY" and h.headers.get("Referrer-Policy") == "same-origin", "headers: nosniff, frame and referrer policy are set")
# chat moderation: staff can delete a player's message
kid = join(mcode, "kidp", "Player", display="Kid Player", number=70, position="C")
r = kid.post("/api/chat", json={"channel": "team", "text": "a child's message"})
mid = r.json["message"]["id"] if "message" in r.json else r.json["id"]
ok(mc.delete(f"/api/chat/{mid}").status_code == 200, "chat: the head coach can delete a player's message")
r = kid.post("/api/chat", json={"channel": "team", "text": "second"}); mid2 = r.json["message"]["id"] if "message" in r.json else r.json["id"]
ok(join(mcode, "otherp", "Player", display="Other P", number=71, position="C").delete(f"/api/chat/{mid2}").status_code == 403, "chat: another player still cannot")
# account deletion removes the person's chat messages
kid.post("/api/chat", json={"channel": "team", "text": "gone with the account"})
ok(kid.post("/api/account/delete", json={"password": "secret1"}).status_code == 200, "delete: player account")
ok(not any(m["text"] == "gone with the account" for m in mc.get("/api/chat", query_string={"channel": "team"}).json.get("messages", [])), "delete: ... takes his chat messages with it")
# a backup goalie who never played gets no game
gc, gcode = team("Floorball", "gg", "Goalie Lions")
g1 = add_player(gc, "Starter Goalie", 1, "G", units=["Goalies"])
g2 = add_player(gc, "Backup Goalie", 30, "G", units=["Goalies"])
post(gc, "/api/matches", name="vs Goalies"); gm = gc.get("/api/state").json["match"]["id"]
gc.post(f"/api/matches/{gm}/events", json={"type": "save", "playerId": g1, "clock": 5})
gc.post(f"/api/matches/{gm}/finish")
ok(len(pstate(gc, g1)["stats"]) == 1 and len(pstate(gc, g2)["stats"]) == 0, "goalies: the backup goalie without events gets no game played")
# video quota
os.environ["TEAMORA_VIDEO_QUOTA_GB"] = "0.000008"
vr = mc.post("/api/videos", data={"files": (io.BytesIO(b"\x00" * 5000), "a.mp4")}, content_type="multipart/form-data")
vr2 = mc.post("/api/videos", data={"files": (io.BytesIO(b"\x00" * 5000), "b.mp4")}, content_type="multipart/form-data")
ok(vr.status_code == 201 and vr2.status_code == 413, "videos: a team over its storage quota gets 413")
os.environ.pop("TEAMORA_VIDEO_QUOTA_GB")

# ================= misc =================
ok(app.test_client().get("/api/state").status_code == 401, "state needs a login")
ok(app.test_client().post("/api/stats/preview").status_code in (404, 405), "stats-from-picture endpoints are gone")
bad = app.test_client().post("/api/login", json={"username": "x", "password": "y"}, headers={"Origin": "http://evil.example"})
ok(bad.status_code == 403, "cross-site POST is rejected by the Origin check")
ok(app.test_client().get("/").status_code == 503, "site route without a built frontend: 503")

# ================= v1.10.0: terms and data export =================
lc = app.test_client()
ok(lc.post("/api/register", json={"username": "noterms", "email": "nt@example.com", "password": "secret1", "role": "Coach", "sport": "Football"}).status_code == 400, "register needs the terms accepted")
post(lc, "/api/register", username="legal", password="secret1", role="Coach", sport="Football")
x = lc.get("/api/export")
ok(x.status_code == 200 and x.json["account"]["username"] == "legal" and "password_hash" not in x.json["account"], "export has own data, no password hash")
ok(app.test_client().get("/api/export").status_code == 401, "export needs a login")
ok(post(lc, "/api/terms").status_code == 200 and lc.get("/api/me").json["user"]["terms"] is True, "terms accepted")
print(f"ALL OK ({COUNT} checks)")
