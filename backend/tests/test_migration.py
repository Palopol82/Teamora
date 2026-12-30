"""Upgrade tests: a real v1.1 database (one private team per user) and a real v1.2 database (web, schema 2)
must both survive the move to the current schema.

Run with:  python tests/test_migration.py   (from the backend folder)
"""
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as appmod
from werkzeug.security import generate_password_hash

V1_SCHEMA = """
CREATE TABLE users(id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL, team_name TEXT NOT NULL, sport TEXT NOT NULL);
CREATE TABLE players(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, number INTEGER NOT NULL, position TEXT NOT NULL, starter INTEGER NOT NULL DEFAULT 0);
CREATE TABLE videos(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL, filename TEXT NOT NULL);
CREATE TABLE keyframes(id TEXT PRIMARY KEY, video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE, time REAL NOT NULL, note TEXT NOT NULL DEFAULT '', shapes TEXT NOT NULL DEFAULT '[]', frame_file TEXT);
CREATE TABLE tactics(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, markers TEXT NOT NULL DEFAULT '[]', shapes TEXT NOT NULL DEFAULT '[]', UNIQUE(user_id, name));
"""


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        sys.exit(1)


data = Path(tempfile.mkdtemp())
(data / "uploads" / "7" / "videos").mkdir(parents=True)
(data / "uploads" / "7" / "frames").mkdir(parents=True)
(data / "uploads" / "7" / "videos" / "vid1.mp4").write_bytes(b"\x00" * 1000)
(data / "uploads" / "7" / "frames" / "k1.jpg").write_bytes(b"\xff\xd8jpg")

con = sqlite3.connect(data / "teamora.db")
con.executescript(V1_SCHEMA)
con.execute("INSERT INTO users VALUES(7,'Palo',?, 'Palo Team','Volleyball')", (generate_password_hash("oldpass1"),))
con.execute("INSERT INTO users VALUES(8,'zed',?, 'Zed FC','Football')", (generate_password_hash("zedpass1"),))
con.execute("INSERT INTO players VALUES('p1',7,'Pat Doe',9,'S',1)")
con.execute("INSERT INTO players VALUES('p2',8,'Zed Roe',1,'GK',0)")
con.execute("INSERT INTO videos VALUES('vid1',7,'old match.mp4','vid1.mp4')")
con.execute("INSERT INTO keyframes VALUES('k1','vid1',3.5,'serve',?, 'k1.jpg')", (json.dumps([{"kind": "Line", "x1": 0, "y1": 0, "x2": 1, "y2": 1, "color": "#fff", "dashed": False}]),))
con.execute("INSERT INTO tactics VALUES('t1',7,'Rotation','[]','[]')")
con.commit()
con.close()

app = appmod.create_app(data, "/nonexistent")
ok((data / "teamora.v1-backup.db").exists(), "backup of the old database was kept")
con = sqlite3.connect(data / "teamora.db")
ok(con.execute("PRAGMA user_version").fetchone()[0] == appmod.SCHEMA_VERSION, "schema version bumped")
con.close()

c = app.test_client()
r = c.post("/api/login", json={"username": "palo", "password": "oldpass1", "role": "Coach"})
ok(r.status_code == 200 and r.json["user"]["role"] == "Coach" and r.json["user"]["displayName"] == "Palo", "old account logs in with old password, now a Coach")
code = r.json["user"]["teamCode"]
ok(len(code) == 6, "got a team code")
s = c.get("/api/state").json
ok(s["team"]["name"] == "Palo Team" and s["team"]["sport"] == "Volleyball", "team created from old account")
ok([p["name"] for p in s["players"]] == ["Pat Doe"] and s["players"][0]["starter"] is True and s["players"][0]["stats"] == [], "players migrated")
ok(s["tactics"][0]["name"] == "Rotation", "tactics migrated")
ok(s["videos"][0]["title"] == "old match.mp4" and s["videos"][0]["keyframes"][0]["note"] == "serve", "video + keyframe migrated")
ok(c.get("/media/video/vid1", headers={"Range": "bytes=0-9"}).status_code == 206, "video file still reachable (folder renamed to team code)")
ok(c.get("/media/frame/k1").status_code == 200, "keyframe still reachable")
ok((data / "uploads" / code).is_dir() and not (data / "uploads" / "7").exists(), "upload folder renamed user id -> team code")

z = app.test_client()
ok(z.post("/api/login", json={"username": "zed", "password": "zedpass1", "role": "Coach"}).status_code == 200, "second account migrated too")
zs = z.get("/api/state").json
ok([p["name"] for p in zs["players"]] == ["Zed Roe"] and zs["team"]["code"] != code, "each old account got its own separate team")

# a player can now join the migrated team
p = app.test_client()
ok(p.post("/api/register", json={"accept": True, "username": "newbie", "email": "newbie@example.com", "password": "secret1", "role": "Player", "display": "New Bie", "code": code, "number": 4, "position": "S"}).status_code == 200, "new player can join the migrated team")
ok(p.get("/api/state").status_code == 403, "...but waits for the head coach to approve him (v1.9.5)")
ok(c.get("/api/state").json["pending"][0]["username"] == "newbie" and c.post("/api/join/newbie", json={"approve": True}).status_code == 200, "the head coach sees and approves the request")
ok(len(p.get("/api/state").json["players"]) == 2, "...then he sees the migrated roster (+ himself)")

# starting again on an already-migrated database must not touch anything
app2 = appmod.create_app(data, "/nonexistent")
ok(app2.test_client().post("/api/login", json={"username": "palo", "password": "oldpass1", "role": "Coach"}).status_code == 200, "second start: nothing re-migrated, still works")

# ---------------------------------------------------------------- v1.2 (schema 2) -> current
# Build a REAL v1.2 database by running the old v1.2 code (kept in the project zip) in its own process.
import subprocess
import textwrap
import zipfile

ZIP = Path(__file__).resolve().parents[2].parent / "teamora.zip"
OLD = Path(os.environ.get("TEAMORA_OLD12", "")) if os.environ.get("TEAMORA_OLD12") else None
if OLD is None and ZIP.exists():
    OLD = Path(tempfile.mkdtemp())
    zipfile.ZipFile(ZIP).extractall(OLD)
if OLD is None or not (OLD / "teamora" / "backend" / "app.py").exists():
    print("SKIP v1.2 migration test (old v1.2 project not found; set TEAMORA_OLD12 to its folder)")
    print("ALL OK")
    sys.exit(0)

d12 = Path(tempfile.mkdtemp())
build = textwrap.dedent("""
    import sys, json, sqlite3
    sys.path.insert(0, sys.argv[1]); import app as A
    a = A.create_app(sys.argv[2], '/nonexistent'); c = a.test_client()
    r = c.post('/api/register', json={"accept": True, 'username':'coach12','password':'secret1','role':'Coach','team':'Old FC','sport':'Football'})
    code = r.json['user']['teamCode']
    for n, no, pos in (('Gus Keeper', 1, 'GK'), ('Pat Striker', 9, 'ST')):
        c.post('/api/players', json={'name': n, 'number': no, 'position': pos, 'starter': True})
    con = sqlite3.connect(sys.argv[2] + '/teamora.db'); con.row_factory = sqlite3.Row
    pid = {r['name']: r['id'] for r in con.execute('SELECT id,name FROM players')}
    con.execute("INSERT INTO game_stats(player_id,label,vals) VALUES(?,?,?)", (pid['Gus Keeper'], 'vs Old', json.dumps([0,0,0,1,0,90])))
    con.execute("INSERT INTO game_stats(player_id,label,vals) VALUES(?,?,?)", (pid['Pat Striker'], 'vs Old', json.dumps([2,1,5,0,0,80])))
    con.commit(); con.close()
    c.put('/api/tactics', json={'name': 'Press', 'markers': [{'x': .5, 'y': .5, 'label': '9', 'own': True}], 'shapes': []})
    c.post('/api/events', json={'title': 'Cup', 'kind': 'Match', 'startsAt': '2031-05-05T18:00', 'location': 'Home'})
    p = a.test_client()
    p.post('/api/register', json={"accept": True, 'username':'pat12','password':'secret1','role':'Player','display':'Pat Striker','code':code})
    ev = c.get('/api/state').json['events'][0]['id']
    p.put('/api/events/%s/rsvp' % ev, json={'going': True})
    p.post('/api/chat', json={'text': 'hello old chat'})
    print(code)
""")
code12 = subprocess.run([sys.executable, "-I", "-c", build, str(OLD / "teamora" / "backend"), str(d12)],
                        capture_output=True, text=True)
ok(code12.returncode == 0, "built a real v1.2 database with the old code" + ("" if code12.returncode == 0 else "\n" + code12.stderr[-600:]))
code12 = code12.stdout.strip().splitlines()[-1]
con = sqlite3.connect(d12 / "teamora.db")
ok(con.execute("PRAGMA user_version").fetchone()[0] == 2, "the test database really is schema 2")
con.close()

app3 = appmod.create_app(d12, "/nonexistent")
ok((d12 / "teamora.v2-backup.db").exists(), "v1.2 backup kept")
con = sqlite3.connect(d12 / "teamora.db")
ok(con.execute("PRAGMA user_version").fetchone()[0] == appmod.SCHEMA_VERSION, "schema version is current")
ok(con.execute("SELECT onboarded FROM teams WHERE code=?", (code12,)).fetchone()[0] == 1, "old teams count as onboarded (no welcome dialog)")
ok(con.execute("SELECT COUNT(*) FROM chat WHERE channel='team'").fetchone()[0] == 1, "old chat message is in the team channel")
con.close()

c3 = app3.test_client()
r = c3.post("/api/login", json={"username": "coach12", "password": "secret1", "role": "Coach"})
ok(r.status_code == 200 and r.json["user"]["role"] == "Coach", "old coach still logs in")
s = c3.get("/api/state").json
by = {p["name"]: p for p in s["players"]}
ok(set(by) == {"Gus Keeper", "Pat Striker"}, "players survive")
ok(by["Pat Striker"]["linked"] is True and by["Gus Keeper"]["linked"] is False, "player account linked to its roster entry by name")
st = by["Pat Striker"]["stats"][0]
ok(st["kind"] == "skater" and st["values"] == [2, 1, 5, 0, 0, 80], "field player stats untouched")
gk = by["Gus Keeper"]["stats"][0]
cols = s["sport"]["sheets"]["goalie"]["stats"]
gv = dict(zip(cols, gk["values"]))
ok(gk["kind"] == "goalie" and gv["Yellow"] == 1 and gv["Minutes"] == 90 and gv["Saves"] == 0 and gv["SA"] == 0, "goalkeeper's old row moved to the goalie sheet")
ok(s["tactics"][0]["name"] == "Press" and s["tactics"][0]["steps"] == [] and s["tactics"][0]["view"] == 0, "tactic survives with new defaults")
ok(s["events"][0]["title"] == "Cup" and s["events"][0]["rsvps"][0]["going"] is True and s["events"][0]["attended"] == [], "event + RSVP survive")
pc = app3.test_client()
ok(pc.post("/api/login", json={"username": "pat12", "password": "secret1", "role": "Player"}).status_code == 200, "old player account logs in")
ps = pc.get("/api/state").json
ok(next(p for p in ps["players"] if p["name"] == "Pat Striker")["me"] is True, "...and is recognised as 'me' in the roster")
ok(pc.get("/api/chat?channel=team").json["messages"][0]["text"] == "hello old chat", "old chat readable")

app4 = appmod.create_app(d12, "/nonexistent")       # second start: nothing is migrated twice
ok(app4.test_client().post("/api/login", json={"username": "coach12", "password": "secret1", "role": "Coach"}).status_code == 200, "second start of the upgraded v1.2 database works")
# ---- a real v1.6 database (schema 3, no e-mail / hand / injury-date columns) ----
d16 = Path(tempfile.mkdtemp())
a0 = appmod.create_app(d16, "/nonexistent")
c0 = a0.test_client()
c0.post("/api/register", json={"accept": True, "username": "old16", "email": "old16@example.com", "password": "secret1", "role": "Coach", "team": "Six", "sport": "Football"})
c0.post("/api/players", json={"name": "Keep Me", "number": 9, "position": "ST"})
con = sqlite3.connect(d16 / "teamora.db")
con.executescript("DROP INDEX users_email; ALTER TABLE users DROP COLUMN email; ALTER TABLE players DROP COLUMN hand; ALTER TABLE players DROP COLUMN injured_until; DROP TABLE password_resets; PRAGMA user_version=3;")
con.commit(); con.close()
a6 = appmod.create_app(d16, "/nonexistent")
ok((d16 / "teamora.v3-backup.db").exists(), "v1.6 backup kept")
c6 = a6.test_client()
ok(c6.post("/api/login", json={"username": "old16", "password": "secret1"}).status_code == 200, "v1.6 account logs in")
ok(c6.get("/api/me").json["user"]["email"] == "", "old accounts start without an email")
ok(c6.post("/api/email", json={"email": "old16@example.com", "password": "secret1"}).status_code == 200, "...and can add one")
st6 = c6.get("/api/state").json
ok([p["name"] for p in st6["players"]] == ["Keep Me"] and st6["players"][0]["hand"] == "", "players survive with the new fields")
ok(sqlite3.connect(d16 / "teamora.db").execute("PRAGMA user_version").fetchone()[0] == appmod.SCHEMA_VERSION, "schema version current")
print("ALL OK")
