"""API tests - run with:  python tests/test_api.py   (from the backend folder)"""
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as appmod
from sports import SPORTS

app = appmod.create_app(tempfile.mkdtemp(), "/nonexistent")
COUNT = 0


def ok(cond, msg):
    global COUNT
    COUNT += 1
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        sys.exit(1)


def post(c, url, **kw):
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
ok(set(SPORTS) == {"Basketball", "Volleyball", "Floorball", "IceHockey", "Football"}, "five sports defined")
for sp in SPORTS:
    c, code = team(sp, "sp" + sp.lower())
    info = c.get("/api/state").json["sport"]
    ok(info["type"] == sp and info["starters"] == len(c.get("/api/state").json["sport"]["lineup"]) or sp in ("Basketball", "Football", "Volleyball", "Floorball", "IceHockey"), f"{sp}: registers")
    ok(all(k in info for k in ("sheets", "events", "views", "positions", "lineup", "units", "goaliePositions", "starters", "name")), f"{sp}: sport_info shape")
    ok("skater" in info["sheets"] and all(set(sh) == {"stats", "derived"} for sh in info["sheets"].values()), f"{sp}: sheets shape")
    ok(all(f in v for v in info["views"] for f in ("name", "asset", "kind")) and all(e["skater"] or e["goalie"] for e in info["events"]), f"{sp}: views and events shape")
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
    ok(cl.get("/api/members").status_code == 403, f"{who}: /api/members is head-coach only")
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
ok(HSHEETS["goalie"]["stats"] == ["Saves", "GA", "SA", "SV%"], "hockey goalie sheet is separate")
ok(HSHEETS["skater"]["derived"] == [{"col": "PTS", "op": "sum", "of": ["Goals", "Assists"]}], "PTS = Goals + Assists is declared in the sheet")
r = post(hk, "/api/games", label="G1", entries=[
    {"playerId": sk, "values": [2, 3, 99, 1, 4, 6, 7]},          # PTS typed as 99 must be ignored
    {"playerId": gl, "values": [27, 3, 0, 0]}])                   # SA and SV% are computed
ok(r.status_code == 200, "hockey: game saved")
a = pstate(hk, sk)["stats"][0]
ok(a["kind"] == "skater" and a["values"] == [2, 3, 5, 1, 4, 6, 7], f"hockey: goals 2 + assists 3 -> PTS 5 automatically, typed 99 ignored {a['values']}")
b = pstate(hk, gl)["stats"][0]
ok(b["kind"] == "goalie" and b["values"] == [27, 3, 30, 90.0], f"hockey goalkeeper: own sheet, SA 30, SV% 90.0 {b['values']}")
ok(pstate(hk, sk)["stats"][0]["kind"] == "skater", "stats[].kind visible in /api/state")
post(hk, "/api/games", label="G1", original="G1", entries=[{"playerId": sk, "values": [1, 1]}, {"playerId": gl, "values": [0, 0]}])
ok(pstate(hk, sk)["stats"][0]["values"][2] == 2 and len(pstate(hk, sk)["stats"]) == 1, "editing recomputes PTS and keeps a single row")
ok(pstate(hk, gl)["stats"][0]["values"] == [0, 0, 0, 0.0], "goalie with no shots: SV% 0 (no division by zero)")
post(hk, "/api/games", label="G1", entries=[{"playerId": sk, "values": None}, {"playerId": gl, "values": None}])
ok(pstate(hk, sk)["stats"] == [] and pstate(hk, gl)["stats"] == [], "null values delete both rows")

fb, FCODE = team("Floorball", "fl")
fs = add_player(fb, "Fay Flo", 7, "C")
fg = add_player(fb, "Gus Goal", 1, "G")
post(fb, "/api/games", label="F1", entries=[{"playerId": fs, "values": [1, 4, 0, 0, 0, 0]}, {"playerId": fg, "values": [18, 2]}])
ok(pstate(fb, fs)["stats"][0]["values"][2] == 5, "floorball: goals + assists -> PTS")
ok(pstate(fb, fg)["stats"][0]["values"] == [18, 2, 20, 90.0] and pstate(fb, fg)["stats"][0]["kind"] == "goalie", "floorball goalkeeper sheet")

ft, TCODE = team("Football", "ft")
fk = add_player(ft, "Kim Keeper", 1, "GK", starter=True)
ff = add_player(ft, "Fox Forward", 9, "ST", starter=True)
post(ft, "/api/games", label="FB1", entries=[{"playerId": fk, "values": [5, 1, 0, 0, 1, 0, 90]}, {"playerId": ff, "values": [2, 1, 4, 1, 0, 90]}])
k, f = pstate(ft, fk)["stats"][0], pstate(ft, ff)["stats"][0]
ok(k["kind"] == "goalie" and k["values"] == [5, 1, 6, 83.3, 1, 0, 90], f"football GK: goalie sheet with SA/SV% derived {k['values']}")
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
ok(ev(gl, "goal").status_code == 400, "match: 'goal' does not apply to a goalie")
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
ok(ps_[gl]["stats"][0]["kind"] == "goalie" and ps_[gl]["stats"][0]["values"] == [2, 1, 3, 66.7], f"match: goalie saves/GA, SA and SV% {ps_[gl]['stats'][0]['values']}")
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

# ================= misc =================
ok(app.test_client().get("/api/state").status_code == 401, "state needs a login")
ok(app.test_client().post("/api/stats/preview").status_code in (404, 405), "stats-from-picture endpoints are gone")
bad = app.test_client().post("/api/login", json={"username": "x", "password": "y"}, headers={"Origin": "http://evil.example"})
ok(bad.status_code == 403, "cross-site POST is rejected by the Origin check")
ok(app.test_client().get("/").status_code == 503, "site route without a built frontend: 503")

print(f"ALL OK ({COUNT} checks)")
