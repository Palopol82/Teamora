"""Teamora backend: Flask + SQLite JSON API  (version 1.3 = desktop version 0913).

* Roles: Coach (head coach: creates the team, gets a 6-character team code, manages members),
  Assistant (full coach rights), Player and Parent (join with the team code).
  Everything is shared per team. Permissions are enforced HERE, not just in the UI:
    - staff (Coach + Assistant) edit roster, stats, videos, tactics, schedule, notes and run live matches
    - players look, RSVP, chat, open their own profile; parents only see roster, schedule, announcements, chat
* Stat sheets: field players and goalkeepers have SEPARATE sheets (see sports.py); derived columns
  (points = goals + assists, save % ...) are computed here whenever stats are saved.
* Also serves the built Astro site (frontend/dist) so one process runs everything in
  production. In development run `npm run dev` in frontend/ - it proxies /api and /media here.
"""
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from datetime import datetime
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, abort, g, jsonify, request, send_file, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from sports import SPORTS, apply_event, derive, is_goalie, sheet_for, sheet_kind, sport_info, sport_of

ROOT = Path(__file__).resolve().parent
VIDEO_EXT = {".mp4", ".webm", ".ogv", ".mov", ".m4v", ".mkv"}   # browsers play mp4/webm best
MAX_SHAPES = 2000
SCHEMA_VERSION = 3
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"     # no 0/O/1/I - easy to read out loud
ROLES = ("Coach", "Assistant", "Player", "Parent")
STAFF = ("Coach", "Assistant")
NOTE_KINDS = ("Announcement", "Drill", "Scouting")
CHANNELS = {"team": "Team", "coaches": "Coaches only", "parents": "Parents"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams(
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  sport TEXT NOT NULL,
  rev INTEGER NOT NULL DEFAULT 0,          -- bumped on every change; lets browsers notice updates cheaply
  onboarded INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('Coach','Assistant','Player','Parent')),
  display_name TEXT NOT NULL,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  child TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS players(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  name TEXT NOT NULL, number INTEGER NOT NULL, position TEXT NOT NULL, position2 TEXT,
  starter INTEGER NOT NULL DEFAULT 0, injured INTEGER NOT NULL DEFAULT 0,
  username TEXT,                           -- linked account (set when the player registers)
  units TEXT NOT NULL DEFAULT '',          -- "Line 1, Power play"
  photo TEXT, notes TEXT NOT NULL DEFAULT '', injury TEXT NOT NULL DEFAULT '', goal TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS game_stats(
  id INTEGER PRIMARY KEY,
  player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
  label TEXT NOT NULL,
  vals TEXT NOT NULL,                      -- JSON list of numbers, in the order of the sheet's columns
  kind TEXT NOT NULL DEFAULT 'skater'      -- which stat sheet: 'skater' or 'goalie'
);
CREATE TABLE IF NOT EXISTS videos(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  title TEXT NOT NULL, filename TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS keyframes(
  id TEXT PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  time REAL NOT NULL, note TEXT NOT NULL DEFAULT '', shapes TEXT NOT NULL DEFAULT '[]', frame_file TEXT
);
CREATE TABLE IF NOT EXISTS video_tags(
  id TEXT PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  time REAL NOT NULL, type TEXT NOT NULL,
  player_id TEXT REFERENCES players(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS tactics(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  name TEXT NOT NULL, markers TEXT NOT NULL DEFAULT '[]', shapes TEXT NOT NULL DEFAULT '[]',
  tag TEXT NOT NULL DEFAULT '', view_idx INTEGER NOT NULL DEFAULT 0, step_ms INTEGER NOT NULL DEFAULT 1500,
  steps TEXT NOT NULL DEFAULT '[]',
  UNIQUE(team_code, name)
);
CREATE TABLE IF NOT EXISTS events(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  title TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('Match','Training')),
  starts_at TEXT NOT NULL,                 -- local time "YYYY-MM-DDTHH:MM"
  location TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
  checked INTEGER NOT NULL DEFAULT 0,      -- attendance has been taken
  attended TEXT NOT NULL DEFAULT '[]'      -- JSON list of player ids
);
CREATE TABLE IF NOT EXISTS rsvps(
  event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  going INTEGER NOT NULL,
  PRIMARY KEY(event_id, user_id)
);
CREATE TABLE IF NOT EXISTS notes(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('Announcement','Drill','Scouting')),
  title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS matches(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  name TEXT NOT NULL, ts INTEGER NOT NULL, finished INTEGER NOT NULL DEFAULT 0,
  events TEXT NOT NULL DEFAULT '[]'        -- JSON list of {id, clock, playerId, type}
);
CREATE TABLE IF NOT EXISTS chat(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  channel TEXT NOT NULL DEFAULT 'team',
  user_id INTEGER,
  sender TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, ts INTEGER NOT NULL    -- ts = epoch milliseconds
);
CREATE TABLE IF NOT EXISTS chat_reads(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT NOT NULL,
  last_id INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(user_id, channel)
);
CREATE INDEX IF NOT EXISTS chat_by_channel ON chat(team_code, channel, id);
"""


def new_code(conn):
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 FROM teams WHERE code=?", (code,)).fetchone():
            return code


def same_name(a, b):
    """Loose match used to link accounts to roster players: 'Jan Novak' == 'novak'."""
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    if not a or not b:
        return False
    return a == b or (len(b) > 2 and b in a) or (len(a) > 2 and a in b)


# ---------------------------------------------------------------- schema / migration
def ensure_schema(db_path: Path, uploads: Path):
    """Create the schema, or upgrade an older database in place (a copy is kept next to it first):

    v1.1 (one private team per user)  -> current: every old account becomes the Coach of its own team
    v1.2 (schema 2)                   -> current: new roles, new columns/tables, goalkeepers move to their own sheet
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        old = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        if old and version < SCHEMA_VERSION:
            conn.close()
            shutil.copy2(db_path, db_path.with_name("teamora.v1-backup.db" if version < 2 else "teamora.v2-backup.db"))
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            if version < 2:
                migrate_v1(conn, uploads)
            else:
                migrate_v2(conn)
        else:
            conn.executescript(SCHEMA)
        conn.execute("PRAGMA journal_mode=WAL")          # readers and the writer do not block each other
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    finally:
        conn.close()


def migrate_v1(conn, uploads: Path):
    conn.executescript("""
        ALTER TABLE users RENAME TO users_v1;     ALTER TABLE players RENAME TO players_v1;
        ALTER TABLE videos RENAME TO videos_v1;   ALTER TABLE keyframes RENAME TO keyframes_v1;
        ALTER TABLE tactics RENAME TO tactics_v1;
    """)
    conn.executescript(SCHEMA)
    team_of = {}
    for u in conn.execute("SELECT * FROM users_v1").fetchall():
        code = new_code(conn)
        team_of[u["id"]] = code
        conn.execute("INSERT INTO teams(code,name,sport,onboarded) VALUES(?,?,?,1)", (code, u["team_name"], u["sport"]))
        conn.execute("INSERT INTO users(id,username,password_hash,role,display_name,team_code) VALUES(?,?,?,?,?,?)",
                     (u["id"], u["username"], u["password_hash"], "Coach", u["username"], code))
    for p in conn.execute("SELECT * FROM players_v1").fetchall():
        conn.execute("INSERT INTO players(id,team_code,name,number,position,starter) VALUES(?,?,?,?,?,?)",
                     (p["id"], team_of[p["user_id"]], p["name"], p["number"], p["position"], p["starter"]))
    for v in conn.execute("SELECT * FROM videos_v1").fetchall():
        conn.execute("INSERT INTO videos(id,team_code,title,filename) VALUES(?,?,?,?)",
                     (v["id"], team_of[v["user_id"]], v["title"], v["filename"]))
    conn.execute("INSERT INTO keyframes(id,video_id,time,note,shapes,frame_file) "
                 "SELECT id,video_id,time,note,shapes,frame_file FROM keyframes_v1")
    for t in conn.execute("SELECT * FROM tactics_v1").fetchall():
        conn.execute("INSERT INTO tactics(id,team_code,name,markers,shapes) VALUES(?,?,?,?,?)",
                     (t["id"], team_of[t["user_id"]], t["name"], t["markers"], t["shapes"]))
    for t in ("keyframes_v1", "videos_v1", "players_v1", "tactics_v1", "users_v1"):
        conn.execute(f"DROP TABLE {t}")
    conn.commit()
    for uid, code in team_of.items():                # uploads/<user id>/... -> uploads/<team code>/...
        src, dst = uploads / str(uid), uploads / code
        if src.is_dir() and not dst.exists():
            src.rename(dst)


def migrate_v2(conn):
    """Schema 2 (web v1.2) -> 3. The users table is rebuilt because its role CHECK changed."""
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.executescript("""
        BEGIN;
        CREATE TABLE users_new(
          id INTEGER PRIMARY KEY,
          username TEXT NOT NULL UNIQUE COLLATE NOCASE,
          password_hash TEXT NOT NULL,
          role TEXT NOT NULL CHECK(role IN ('Coach','Assistant','Player','Parent')),
          display_name TEXT NOT NULL,
          team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
          child TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO users_new(id,username,password_hash,role,display_name,team_code)
          SELECT id,username,password_hash,role,display_name,team_code FROM users;
        DROP TABLE users;
        ALTER TABLE users_new RENAME TO users;
        ALTER TABLE teams ADD COLUMN onboarded INTEGER NOT NULL DEFAULT 0;
        UPDATE teams SET onboarded = 1;
        ALTER TABLE players ADD COLUMN position2 TEXT;
        ALTER TABLE players ADD COLUMN injured INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE players ADD COLUMN username TEXT;
        ALTER TABLE players ADD COLUMN units TEXT NOT NULL DEFAULT '';
        ALTER TABLE players ADD COLUMN photo TEXT;
        ALTER TABLE players ADD COLUMN notes TEXT NOT NULL DEFAULT '';
        ALTER TABLE players ADD COLUMN injury TEXT NOT NULL DEFAULT '';
        ALTER TABLE players ADD COLUMN goal TEXT NOT NULL DEFAULT '';
        ALTER TABLE game_stats ADD COLUMN kind TEXT NOT NULL DEFAULT 'skater';
        ALTER TABLE tactics ADD COLUMN tag TEXT NOT NULL DEFAULT '';
        ALTER TABLE tactics ADD COLUMN view_idx INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE tactics ADD COLUMN step_ms INTEGER NOT NULL DEFAULT 1500;
        ALTER TABLE tactics ADD COLUMN steps TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE events ADD COLUMN checked INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE events ADD COLUMN attended TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE chat ADD COLUMN channel TEXT NOT NULL DEFAULT 'team';
        ALTER TABLE chat ADD COLUMN user_id INTEGER;
        COMMIT;
    """)
    conn.executescript(SCHEMA)                       # the new tables (and the chat index)
    conn.execute("PRAGMA foreign_keys=ON")
    for u in conn.execute("SELECT * FROM users WHERE role='Player'").fetchall():     # link accounts to roster players
        for p in conn.execute("SELECT * FROM players WHERE team_code=? AND username IS NULL", (u["team_code"],)).fetchall():
            if same_name(p["name"], u["display_name"]):
                conn.execute("UPDATE players SET username=? WHERE id=?", (u["username"], p["id"]))
                break
    for t in conn.execute("SELECT * FROM teams").fetchall():      # goalkeepers: their old rows move to the goalie sheet
        sport = sport_of(t["sport"])
        if "goalie" not in sport["sheets"]:
            continue
        old_cols, new_sheet = sport["sheets"]["skater"]["stats"], sport["sheets"]["goalie"]
        for p in conn.execute("SELECT id, position FROM players WHERE team_code=?", (t["code"],)).fetchall():
            if not is_goalie(sport, p["position"]):
                continue
            for row in conn.execute("SELECT * FROM game_stats WHERE player_id=? AND kind='skater'", (p["id"],)).fetchall():
                old = dict(zip(old_cols, json.loads(row["vals"])))
                vals = derive(new_sheet, [old.get(c, 0) for c in new_sheet["stats"]])
                conn.execute("UPDATE game_stats SET vals=?, kind='goalie' WHERE id=?", (json.dumps(vals), row["id"]))
    conn.commit()


# ---------------------------------------------------------------- app
def create_app(data_dir=None, dist_dir=None):
    app = Flask(__name__)
    data = Path(data_dir or os.environ.get("TEAMORA_DATA", ROOT / "instance"))
    dist = Path(dist_dir or os.environ.get("TEAMORA_DIST", ROOT.parent / "frontend" / "dist"))
    uploads = data / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)

    key_file = data / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    app.config.update(
        SECRET_KEY=key_file.read_text().strip(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",          # blocks cross-site form posts (CSRF)
        SESSION_COOKIE_SECURE=os.environ.get("TEAMORA_HTTPS") == "1",
        MAX_CONTENT_LENGTH=2 * 1024 ** 3,       # 2 GB uploads
    )
    ensure_schema(data / "teamora.db", uploads)

    # ---------------- database ----------------
    def db():
        if "db" not in g:
            g.db = sqlite3.connect(data / "teamora.db", timeout=15)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_):
        d = g.pop("db", None)
        if d is not None:
            d.close()

    # ---------------- helpers ----------------
    def err(msg, code=400):
        return jsonify(error=msg), code

    def me():
        uid = session.get("uid")
        if uid is None:
            return None
        return db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

    def login_required(f):
        @wraps(f)
        def wrapper(*a, **kw):
            u = me()
            if u is None:
                return err("Not logged in.", 401)
            g.user = u
            g.team = db().execute("SELECT * FROM teams WHERE code=?", (u["team_code"],)).fetchone()
            g.sport = sport_of(g.team["sport"])
            return f(*a, **kw)
        return wrapper

    def role_required(*roles, message="Only the coach can do that."):
        def deco(f):
            @wraps(f)
            @login_required
            def wrapper(*a, **kw):
                if g.user["role"] not in roles:
                    return err(message, 403)
                return f(*a, **kw)
            return wrapper
        return deco

    staff_required = role_required(*STAFF)                                   # Coach + Assistant
    head_required = role_required("Coach", message="Only the head coach can do that.")
    no_parents = role_required("Coach", "Assistant", "Player", message="Parents cannot open this.")

    def is_staff():
        return g.user["role"] in STAFF

    def user_json(u):
        return {"username": u["username"], "displayName": u["display_name"], "role": u["role"],
                "teamCode": u["team_code"], "child": u["child"]}

    def bump():
        """Mark the team's data as changed (inside the caller's transaction) and return the new revision."""
        db().execute("UPDATE teams SET rev = rev + 1 WHERE code=?", (g.user["team_code"],))
        return db().execute("SELECT rev FROM teams WHERE code=?", (g.user["team_code"],)).fetchone()[0]

    def clean_list(v, limit=MAX_SHAPES):
        """Markers/shapes arrive from the browser: accept only a bounded list of dicts."""
        if not isinstance(v, list) or len(v) > limit or not all(isinstance(x, dict) for x in v):
            return None
        return v

    def clean_steps(v):
        if not isinstance(v, list) or len(v) > 200:
            return None
        out = []
        for s in v:
            if not isinstance(s, dict):
                return None
            xs, ys = s.get("xs"), s.get("ys")
            if not isinstance(xs, list) or not isinstance(ys, list) or len(xs) > 500 or len(ys) > 500:
                return None
            try:
                out.append({"xs": [float(x) for x in xs], "ys": [float(y) for y in ys]})
            except (TypeError, ValueError):
                return None
        return out

    def team_dir(sub):
        p = uploads / g.user["team_code"] / sub
        p.mkdir(parents=True, exist_ok=True)
        return p

    def rm(path):
        try:
            Path(path).unlink()
        except OSError:
            pass

    @app.before_request
    def same_origin_only():
        # extra CSRF guard on top of SameSite=Lax: browsers send Origin on cross-site POSTs
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("Origin")
            if origin and urlparse(origin).netloc != request.host:
                abort(403)

    failures = {}   # (ip, username) -> [timestamps]; simple brute-force throttle
    lookups = {}    # ip -> [timestamps]; throttle for the public team-code lookup

    # ---------------- auth ----------------
    @app.get("/api/team-info")
    def team_info():
        """Public: which positions can a new player pick for this team code? (nothing else is revealed)"""
        ip = request.remote_addr
        recent = [t for t in lookups.get(ip, []) if time.time() - t < 300]
        lookups[ip] = recent + [time.time()]
        if len(recent) >= 60:
            return err("Too many attempts. Try again in a few minutes.", 429)
        code = request.args.get("code", "").strip().upper()
        t = db().execute("SELECT sport FROM teams WHERE code=?", (code,)).fetchone()
        if not t:
            return err("No team found with that code. Ask your coach for it.", 404)
        info = sport_info(t["sport"])
        return jsonify(sport=info["type"], positions=info["positions"])

    @app.post("/api/register")
    def register():
        j = request.get_json(silent=True) or {}
        u, pw, role = str(j.get("username", "")).strip(), str(j.get("password", "")), j.get("role")
        if len(u) < 3 or not re.fullmatch(r"[A-Za-z0-9_-]+", u):
            return err("Username: 3+ characters (letters, digits, _ or -).")
        if len(pw) < 6:
            return err("Password must have at least 6 characters.")
        if role not in ROLES:
            return err("Choose Coach, Assistant, Player or Parent.")
        d = db()
        if d.execute("SELECT 1 FROM users WHERE username=?", (u,)).fetchone():
            return err("That username is already taken.", 409)

        child, pos1, pos2, number = "", None, None, 0
        if role == "Coach":
            sport = j.get("sport")
            if sport not in SPORTS:
                return err("Please choose your sport.")
            team = (str(j.get("team", "")).strip() or f"{u}'s team")[:60]
            code, display = new_code(d), u
        else:
            display = str(j.get("display", "")).strip()[:40]
            code = str(j.get("code", "")).strip().upper()
            trow = d.execute("SELECT * FROM teams WHERE code=?", (code,)).fetchone()
            if not trow:
                return err("No team found with that code. Ask your coach for it.", 404)
            if len(display) < 2:
                return err("Please enter your name.")
            if role == "Parent":
                child = str(j.get("child", "")).strip()[:40]
                if len(child) < 2:
                    return err("Please enter your child's name.")
            if role == "Player":
                codes = {p[0] for p in sport_of(trow["sport"])["positions"]}
                pos1 = j.get("position")
                if pos1 not in codes:
                    return err("Enter a valid team code and pick your main position.")
                pos2 = j.get("position2") if j.get("position2") in codes and j.get("position2") != pos1 else None
                try:
                    number = int(j.get("number", 0))
                except (TypeError, ValueError):
                    number = 0
                number = max(0, min(99, number))
        if role == "Coach":
            d.execute("INSERT INTO teams(code,name,sport) VALUES(?,?,?)", (code, team, sport))
        cur = d.execute("INSERT INTO users(username,password_hash,role,display_name,team_code,child) VALUES(?,?,?,?,?,?)",
                        (u, generate_password_hash(pw), role, display, code, child))
        if role == "Player":
            # show the new player in the roster (link an existing roster entry with the same name instead of duplicating it)
            ex = next((p for p in d.execute("SELECT * FROM players WHERE team_code=? AND username IS NULL", (code,))
                       if same_name(p["name"], display)), None)
            if ex:
                d.execute("UPDATE players SET username=?, position2=COALESCE(position2, ?) WHERE id=?", (u, pos2, ex["id"]))
            else:
                d.execute("INSERT INTO players(id,team_code,name,number,position,position2,username) VALUES(?,?,?,?,?,?,?)",
                          (uuid.uuid4().hex, code, display, number, pos1, pos2, u))
            d.execute("UPDATE teams SET rev = rev + 1 WHERE code=?", (code,))
        d.commit()
        session.clear()
        session["uid"] = cur.lastrowid
        return jsonify(user=user_json(me()))

    @app.post("/api/login")
    def login():
        j = request.get_json(silent=True) or {}
        u, pw, role = str(j.get("username", "")).strip(), str(j.get("password", "")), j.get("role")
        k = (request.remote_addr, u.lower())
        recent = [t for t in failures.get(k, []) if time.time() - t < 300]
        if len(recent) >= 10:
            return err("Too many attempts. Try again in a few minutes.", 429)
        row = db().execute("SELECT * FROM users WHERE username=?", (u,)).fetchone()
        if not row or not check_password_hash(row["password_hash"], pw):
            failures[k] = recent + [time.time()]
            return err("Wrong username or password.", 401)
        if role in ROLES and row["role"] != role:
            return err(f"This is a {row['role'].lower()} account - switch the selector above.")
        failures.pop(k, None)
        session.clear()
        session["uid"] = row["id"]
        return jsonify(user=user_json(row))

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/me")
    def whoami():
        u = me()
        return jsonify(user=user_json(u) if u else None)

    # ---------------- state ----------------
    def units_list(s):
        return [x.strip() for x in (s or "").split(",") if x.strip()]

    def player_json(r, stats, staff, mine):
        """Private fields: coach notes only for staff; injury text and personal goal for staff and the player himself."""
        return {
            "id": r["id"], "name": r["name"], "number": r["number"], "position": r["position"], "position2": r["position2"] or "",
            "starter": bool(r["starter"]), "injured": bool(r["injured"]), "linked": bool(r["username"]), "me": mine,
            "units": units_list(r["units"]), "hasPhoto": bool(r["photo"]),
            "injury": r["injury"] if staff or mine else "", "goal": r["goal"] if staff or mine else "",
            "notes": r["notes"] if staff else "", "stats": stats,
        }

    def stats_of(pid=None):
        d, code = db(), g.user["team_code"]
        q = "SELECT gs.* FROM game_stats gs JOIN players p ON p.id=gs.player_id WHERE p.team_code=?"
        args = [code]
        if pid:
            q += " AND gs.player_id=?"
            args.append(pid)
        out = {}
        for s in d.execute(q + " ORDER BY gs.id", args):
            out.setdefault(s["player_id"], []).append({"label": s["label"], "kind": s["kind"], "values": json.loads(s["vals"])})
        return out

    def is_me(r):
        u = g.user
        return u["role"] == "Player" and (r["username"] == u["username"] or (not r["username"] and same_name(r["name"], u["display_name"])))

    def players_state(pid=None):
        parent = g.user["role"] == "Parent"           # parents see the roster only, never stats or profiles
        stats = {} if parent else stats_of(pid)
        q, args = "SELECT * FROM players WHERE team_code=?", [g.user["team_code"]]
        if pid:
            q += " AND id=?"
            args.append(pid)
        return [player_json(r, stats.get(r["id"], []), is_staff(), is_me(r))
                for r in db().execute(q + " ORDER BY rowid", args)]

    def keyframe_json(r):
        return {"id": r["id"], "time": r["time"], "note": r["note"], "shapes": json.loads(r["shapes"]), "hasFrame": bool(r["frame_file"])}

    def tag_json(r):
        return {"id": r["id"], "time": r["time"], "type": r["type"], "playerId": r["player_id"]}

    def videos_state():
        d, out = db(), []
        for v in d.execute("SELECT * FROM videos WHERE team_code=? ORDER BY rowid", (g.user["team_code"],)):
            kfs = d.execute("SELECT * FROM keyframes WHERE video_id=? ORDER BY time", (v["id"],)).fetchall()
            tags = d.execute("SELECT * FROM video_tags WHERE video_id=? ORDER BY time", (v["id"],)).fetchall()
            out.append({"id": v["id"], "title": v["title"], "keyframes": [keyframe_json(k) for k in kfs], "tags": [tag_json(t) for t in tags]})
        return out

    def tactic_json(r):
        return {"id": r["id"], "name": r["name"], "tag": r["tag"], "view": r["view_idx"], "stepMs": r["step_ms"],
                "markers": json.loads(r["markers"]), "shapes": json.loads(r["shapes"]), "steps": json.loads(r["steps"])}

    def rsvp_name(r):
        return f"{r['child']} (parent)" if r["role"] == "Parent" and r["child"] else r["display_name"]

    def events_state(only=None):
        d, code = db(), g.user["team_code"]
        rs = {}
        for r in d.execute("SELECT r.event_id, r.going, u.username, u.display_name, u.role, u.child FROM rsvps r "
                           "JOIN users u ON u.id=r.user_id JOIN events e ON e.id=r.event_id WHERE e.team_code=?", (code,)):
            rs.setdefault(r["event_id"], []).append({"user": r["username"], "display": rsvp_name(r), "going": bool(r["going"])})
        staff = is_staff()
        q, args = "SELECT * FROM events WHERE team_code=?", [code]
        if only:
            q += " AND id=?"
            args.append(only)
        return [{"id": e["id"], "title": e["title"], "kind": e["kind"], "startsAt": e["starts_at"], "location": e["location"],
                 "notes": e["notes"], "rsvps": rs.get(e["id"], []),
                 "checked": bool(e["checked"]) if staff else False, "attended": json.loads(e["attended"]) if staff else []}
                for e in d.execute(q + " ORDER BY starts_at, rowid", args)]

    def note_json(r):
        return {"id": r["id"], "kind": r["kind"], "title": r["title"], "body": r["body"], "author": r["author"], "ts": r["ts"]}

    def visible_kinds():
        role = g.user["role"]
        return ("Announcement", "Drill", "Scouting") if role in STAFF else ("Announcement",) if role == "Parent" else ("Announcement", "Drill")

    def match_json(r):
        return {"id": r["id"], "name": r["name"], "ts": r["ts"], "events": json.loads(r["events"])}

    def open_match():
        r = db().execute("SELECT * FROM matches WHERE team_code=? AND finished=0 ORDER BY ts DESC, rowid DESC LIMIT 1",
                         (g.user["team_code"],)).fetchone()
        return match_json(r) if r else None

    @app.get("/api/state")
    @login_required
    def state():
        # ?rev=N lets the browser poll cheaply: nothing changed -> tiny answer
        known = request.args.get("rev", type=int)
        if known is not None and known == g.team["rev"]:
            return jsonify(unchanged=True, rev=g.team["rev"])
        d, code, role = db(), g.user["team_code"], g.user["role"]
        parent = role == "Parent"
        kinds = visible_kinds()
        notes = d.execute(f"SELECT * FROM notes WHERE team_code=? AND kind IN ({','.join('?' * len(kinds))}) ORDER BY ts DESC, rowid DESC",
                          (code, *kinds)).fetchall()
        return jsonify(
            rev=g.team["rev"],
            user=user_json(g.user),
            team={"code": code, "name": g.team["name"], "sport": g.team["sport"], "onboarded": bool(g.team["onboarded"])},
            sport=sport_info(g.team["sport"]),
            players=players_state(),
            videos=[] if parent else videos_state(),
            tactics=[] if parent else [tactic_json(r) for r in d.execute("SELECT * FROM tactics WHERE team_code=? ORDER BY name", (code,))],
            events=events_state(),
            notes=[note_json(r) for r in notes],
            match=open_match() if is_staff() else None,
        )

    # ---------------- team: onboarding + members (head coach) ----------------
    @app.post("/api/team/onboarded")
    @head_required
    def onboarded():
        db().execute("UPDATE teams SET onboarded=1 WHERE code=?", (g.user["team_code"],))
        db().commit()          # no rev bump: nothing visible changed
        return jsonify(ok=True)

    @app.get("/api/members")
    @head_required
    def members():
        rows = db().execute("SELECT * FROM users WHERE team_code=? AND id<>? ORDER BY role, username",
                            (g.user["team_code"], g.user["id"])).fetchall()
        return jsonify(members=[{"username": r["username"], "displayName": r["display_name"], "role": r["role"], "child": r["child"]} for r in rows])

    @app.delete("/api/members")
    @head_required
    def remove_members():
        names = (request.get_json(silent=True) or {}).get("usernames")
        if not isinstance(names, list) or not names or len(names) > 500:
            return err("Select who to remove.")
        d, code, n = db(), g.user["team_code"], 0
        for name in names:
            row = d.execute("SELECT * FROM users WHERE username=? AND team_code=? AND id<>?", (str(name), code, g.user["id"])).fetchone()
            if row:
                d.execute("UPDATE players SET username=NULL WHERE team_code=? AND username=?", (code, row["username"]))
                d.execute("DELETE FROM users WHERE id=?", (row["id"],))
                n += 1
        rev = bump()
        d.commit()
        return jsonify(removed=n, rev=rev)

    # ---------------- players (staff) ----------------
    def starters_full():
        return g.sport["starters"]

    def starter_count(exclude=None):
        return db().execute("SELECT COUNT(*) FROM players WHERE team_code=? AND starter=1 AND id IS NOT ?",
                            (g.user["team_code"], exclude)).fetchone()[0]

    def parse_player(j, partial=False):
        out = {}
        codes = {p[0] for p in g.sport["positions"]}
        if "name" in j or not partial:
            n = str(j.get("name", "")).strip()
            if not n or len(n) > 60:
                return None, "Name is required (max 60 characters)."
            out["name"] = n
        if "number" in j or not partial:
            try:
                n = int(j.get("number", 0))
            except (TypeError, ValueError):
                return None, "Number must be 0-99."
            if not 0 <= n <= 99:
                return None, "Number must be 0-99."
            out["number"] = n
        if "position" in j or not partial:
            if j.get("position") not in codes:
                return None, "Unknown position."
            out["position"] = j["position"]
        if "position2" in j:
            p2 = j.get("position2") or None
            if p2 is not None and p2 not in codes:
                return None, "Unknown position."
            out["position2"] = p2
        if "starter" in j:
            out["starter"] = bool(j["starter"])
        if "injured" in j:
            out["injured"] = bool(j["injured"])
        if "units" in j:
            u = j["units"]
            if not isinstance(u, list) or any(x not in g.sport["units"] for x in u):
                return None, "Unknown line."
            out["units"] = ", ".join(x for x in g.sport["units"] if x in u)
        for k, lim in (("injury", 200), ("goal", 300), ("notes", 3000)):
            if k in j:
                out[k] = str(j[k] or "").strip()[:lim]
        return out, None

    def one_player(pid):
        row = db().execute("SELECT * FROM players WHERE id=? AND team_code=?", (pid, g.user["team_code"])).fetchone()
        if not row:
            abort(404)
        return row

    def player_with_stats(pid):
        return players_state(pid)[0]

    @app.post("/api/players")
    @staff_required
    def add_player():
        p, e = parse_player(request.get_json(silent=True) or {})
        if e:
            return err(e)
        demoted = False
        if p.get("position2") == p["position"]:
            p["position2"] = None
        if p.get("starter") and starter_count() >= starters_full():
            p["starter"], demoted = False, True    # same rule as the desktop app
        pid = uuid.uuid4().hex
        db().execute("INSERT INTO players(id,team_code,name,number,position,position2,starter) VALUES(?,?,?,?,?,?,?)",
                     (pid, g.user["team_code"], p["name"], p["number"], p["position"], p.get("position2"), int(p.get("starter", False))))
        rev = bump()
        db().commit()
        return jsonify(player=player_with_stats(pid), demoted=demoted, rev=rev), 201

    @app.post("/api/players/bulk")
    @staff_required
    def import_players():
        """Roster import: the browser parses a CSV file / pasted Excel rows into [{name, number, position}]."""
        rows = (request.get_json(silent=True) or {}).get("rows")
        if not isinstance(rows, list) or not rows or len(rows) > 300:
            return err("Nothing to import.")
        d, code, pos = db(), g.user["team_code"], g.sport["positions"]
        existing = [(r["number"], r["name"]) for r in d.execute("SELECT number, name FROM players WHERE team_code=?", (code,))]
        added = skipped = 0
        for r in rows:
            if not isinstance(r, dict):
                continue
            name = str(r.get("name", "")).strip()[:60]
            if not name:
                continue
            try:
                no = max(0, min(99, int(r.get("number", 0))))
            except (TypeError, ValueError):
                no = 0
            pc = str(r.get("position", "")).strip()
            hit = next((p for p in pos if p[0].lower() == pc.lower()), None) \
                or (next((p for p in pos if pc and pc.lower() in p[1].lower()), None) if pc else None) or pos[0]
            if any(n == no and same_name(x, name) for n, x in existing):
                skipped += 1
                continue
            d.execute("INSERT INTO players(id,team_code,name,number,position) VALUES(?,?,?,?,?)", (uuid.uuid4().hex, code, name, no, hit[0]))
            existing.append((no, name))
            added += 1
        rev = bump()
        d.commit()
        return jsonify(added=added, skipped=skipped, players=players_state(), rev=rev)

    @app.patch("/api/players/<pid>")
    @staff_required
    def edit_player(pid):
        row = one_player(pid)
        p, e = parse_player(request.get_json(silent=True) or {}, partial=True)
        if e:
            return err(e)
        injured = p.get("injured", bool(row["injured"]))
        if injured:
            if p.get("starter"):
                return err("An injured player cannot be a starter.", 409)
            if "injured" in p:
                p["starter"] = False                 # becoming injured removes him from the starting lineup
        if p.get("starter") and not row["starter"] and starter_count(pid) >= starters_full():
            return err(f"The starting lineup is full ({starters_full()}).", 409)
        position = p.get("position", row["position"])
        if ("position" in p or "position2" in p) and p.get("position2", row["position2"]) == position:
            p["position2"] = None
        if p:
            cols = ", ".join(f"{k}=?" for k in p)
            db().execute(f"UPDATE players SET {cols} WHERE id=?",
                         [int(v) if k in ("starter", "injured") else v for k, v in p.items()] + [pid])
        rev = bump()
        db().commit()
        return jsonify(player=player_with_stats(pid), rev=rev)

    @app.delete("/api/players/<pid>")
    @staff_required
    def del_player(pid):
        row = db().execute("SELECT photo FROM players WHERE id=? AND team_code=?", (pid, g.user["team_code"])).fetchone()
        if row and row["photo"]:
            rm(team_dir("photos") / row["photo"])
        db().execute("DELETE FROM players WHERE id=? AND team_code=?", (pid, g.user["team_code"]))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.delete("/api/players/<pid>/stats")
    @staff_required
    def clear_stats(pid):
        one_player(pid)
        db().execute("DELETE FROM game_stats WHERE player_id=?", (pid,))
        rev = bump()
        db().commit()
        return jsonify(player=player_with_stats(pid), rev=rev)

    @app.post("/api/players/<pid>/photo")
    @staff_required
    def set_photo(pid):
        row = one_player(pid)
        f = request.files.get("photo")
        if not f or f.mimetype not in ("image/jpeg", "image/png"):
            return err("Please pick a JPEG or PNG picture.")
        blob = f.read()
        if len(blob) > 3 * 1024 * 1024:
            return err("The picture is too large (max 3 MB).")
        name = pid + (".png" if f.mimetype == "image/png" else ".jpg")
        if row["photo"] and row["photo"] != name:
            rm(team_dir("photos") / row["photo"])
        (team_dir("photos") / name).write_bytes(blob)
        db().execute("UPDATE players SET photo=? WHERE id=?", (name, pid))
        rev = bump()
        db().commit()
        return jsonify(player=player_with_stats(pid), rev=rev)

    @app.get("/media/photo/<pid>")
    @no_parents
    def media_photo(pid):
        row = one_player(pid)
        if not row["photo"] or not (is_staff() or is_me(row)):
            abort(404)
        return send_file(team_dir("photos") / row["photo"], max_age=0)

    # ---------------- stats: the game sheet (staff) ----------------
    def row_kind(p):
        return sheet_kind(g.sport, p["position"])

    @app.post("/api/games")
    @staff_required
    def save_game():
        """Save (or edit) one game for every player of the dialog. Each entry is {playerId, values|null}.
        values follow the player's OWN sheet (field players / goalkeepers); derived columns are computed here.
        null = the row was left empty: no stats for that game."""
        j = request.get_json(silent=True) or {}
        label = (str(j.get("label", "")).strip() or datetime.now().strftime("%d %b %Y"))[:80]
        original = str(j["original"]).strip() if isinstance(j.get("original"), str) else None
        entries = j.get("entries")
        if not isinstance(entries, list) or not entries or len(entries) > 300:
            return err("Nothing to save.")
        d = db()
        players = {r["id"]: r for r in d.execute("SELECT * FROM players WHERE team_code=?", (g.user["team_code"],))}
        for e in entries:                                   # validate everything first, then write
            if not isinstance(e, dict) or e.get("playerId") not in players:
                return err("Bad stats data.")
            v = e.get("values")
            if v is not None and (not isinstance(v, list) or len(v) > 30):
                return err("Bad stats data.")
        for e in entries:
            p = players[e["playerId"]]
            kind = row_kind(p)
            old = d.execute("SELECT id, label FROM game_stats WHERE player_id=? AND kind=? AND (label=? OR label=?) ORDER BY id",
                            (p["id"], kind, original if original is not None else label, label)).fetchall()
            keep, drop = (old[0], old[1:]) if old else (None, [])
            for r in drop:
                d.execute("DELETE FROM game_stats WHERE id=?", (r["id"],))
            if e["values"] is None:
                if keep:
                    d.execute("DELETE FROM game_stats WHERE id=?", (keep["id"],))
                continue
            vals = json.dumps(derive(sheet_for(g.sport, kind), e["values"]))
            if keep:
                d.execute("UPDATE game_stats SET label=?, vals=? WHERE id=?", (label, vals, keep["id"]))
            else:
                d.execute("INSERT INTO game_stats(player_id,label,vals,kind) VALUES(?,?,?,?)", (p["id"], label, vals, kind))
        rev = bump()
        d.commit()
        return jsonify(players=players_state(), rev=rev)

    @app.delete("/api/games")
    @staff_required
    def delete_game():
        label = request.args.get("label", "")
        if not label:
            return err("Which game?")
        db().execute("DELETE FROM game_stats WHERE label=? AND player_id IN (SELECT id FROM players WHERE team_code=?)",
                     (label, g.user["team_code"]))
        rev = bump()
        db().commit()
        return jsonify(players=players_state(), rev=rev)

    # ---------------- live match (staff) ----------------
    def team_match(mid):
        r = db().execute("SELECT * FROM matches WHERE id=? AND team_code=?", (mid, g.user["team_code"])).fetchone()
        if not r:
            abort(404)
        return r

    def event_def(code):
        return next((e for e in g.sport["events"] if e["code"] == code), None)

    @app.post("/api/matches")
    @staff_required
    def new_match():
        name = str((request.get_json(silent=True) or {}).get("name", "")).strip()[:80]
        if not name:
            return err("Give it a title.")
        mid = uuid.uuid4().hex
        db().execute("INSERT INTO matches(id,team_code,name,ts) VALUES(?,?,?,?)", (mid, g.user["team_code"], name, int(time.time() * 1000)))
        rev = bump()
        db().commit()
        return jsonify(match=match_json(team_match(mid)), rev=rev), 201

    @app.post("/api/matches/<mid>/events")
    @staff_required
    def log_event(mid):
        m = team_match(mid)
        if m["finished"]:
            return err("This match is already finished.", 409)
        j = request.get_json(silent=True) or {}
        p = db().execute("SELECT * FROM players WHERE id=? AND team_code=?", (j.get("playerId"), g.user["team_code"])).fetchone()
        ev = event_def(j.get("type"))
        if not p or not ev:
            return err("Select a player in the list first.")
        if not ev.get(row_kind(p)):
            return err("That event does not apply to this player.")
        try:
            clock = max(0, int(j.get("clock", 0)))
        except (TypeError, ValueError):
            clock = 0
        events = json.loads(m["events"])
        if len(events) >= 5000:
            return err("Too many events in one match.")
        item = {"id": uuid.uuid4().hex, "clock": clock, "playerId": p["id"], "type": ev["code"]}
        events.append(item)
        db().execute("UPDATE matches SET events=? WHERE id=?", (json.dumps(events), mid))
        rev = bump()
        db().commit()
        return jsonify(event=item, rev=rev), 201

    @app.delete("/api/matches/<mid>/events/<eid>")
    @staff_required
    def del_event_log(mid, eid):
        m = team_match(mid)
        events = [e for e in json.loads(m["events"]) if e["id"] != eid]
        db().execute("UPDATE matches SET events=? WHERE id=?", (json.dumps(events), mid))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.post("/api/matches/<mid>/finish")
    @staff_required
    def finish_match(mid):
        """Build every player's stat row from the logged events (like the desktop app) and save it as one game."""
        m = team_match(mid)
        if m["finished"]:
            return err("This match is already finished.", 409)
        events, d, saved = json.loads(m["events"]), db(), 0
        for p in d.execute("SELECT * FROM players WHERE team_code=? ORDER BY rowid", (g.user["team_code"],)).fetchall():
            evs = [e for e in events if e["playerId"] == p["id"]]
            if not evs and not p["starter"]:
                continue
            kind = row_kind(p)
            sheet = sheet_for(g.sport, kind)
            vals = [0.0] * len(sheet["stats"])
            for e in evs:
                ev = event_def(e["type"])
                if ev and ev.get(kind):
                    vals = apply_event(sheet, vals, ev[kind])
            d.execute("DELETE FROM game_stats WHERE player_id=? AND label=?", (p["id"], m["name"]))
            d.execute("INSERT INTO game_stats(player_id,label,vals,kind) VALUES(?,?,?,?)", (p["id"], m["name"], json.dumps(derive(sheet, vals)), kind))
            saved += 1
        d.execute("UPDATE matches SET finished=1 WHERE id=?", (mid,))
        rev = bump()
        d.commit()
        return jsonify(players=players_state(), saved=saved, name=m["name"], rev=rev)

    @app.delete("/api/matches/<mid>")
    @staff_required
    def discard_match(mid):
        team_match(mid)
        db().execute("DELETE FROM matches WHERE id=?", (mid,))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    # ---------------- videos, keyframes, tags (not for parents) ----------------
    @app.post("/api/videos")
    @staff_required
    def upload_videos():
        made = []
        for f in request.files.getlist("files"):
            ext = Path(f.filename or "").suffix.lower()
            if ext not in VIDEO_EXT:
                return err(f"Unsupported file type: {f.filename}")
            vid = uuid.uuid4().hex
            name = vid + ext
            f.save(team_dir("videos") / name)
            title = Path(f.filename).name[:120]
            db().execute("INSERT INTO videos(id,team_code,title,filename) VALUES(?,?,?,?)", (vid, g.user["team_code"], title, name))
            made.append({"id": vid, "title": title, "keyframes": [], "tags": []})
        rev = bump()
        db().commit()
        return jsonify(videos=made, rev=rev), 201

    def team_video(vid):
        row = db().execute("SELECT * FROM videos WHERE id=? AND team_code=?", (vid, g.user["team_code"])).fetchone()
        if not row:
            abort(404)
        return row

    @app.delete("/api/videos/<vid>")
    @staff_required
    def del_video(vid):
        v = team_video(vid)
        for k in db().execute("SELECT frame_file FROM keyframes WHERE video_id=?", (vid,)):
            if k["frame_file"]:
                rm(team_dir("frames") / k["frame_file"])
        rm(team_dir("videos") / v["filename"])
        db().execute("DELETE FROM videos WHERE id=?", (vid,))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.get("/media/video/<vid>")
    @no_parents
    def media_video(vid):
        v = team_video(vid)
        return send_file(team_dir("videos") / v["filename"], conditional=True)   # supports Range (seeking)

    @app.post("/api/videos/<vid>/keyframes")
    @staff_required
    def add_keyframe(vid):
        team_video(vid)
        try:
            t = float(request.form.get("time", 0))
        except ValueError:
            return err("Bad time.")
        note = request.form.get("note", "").strip()[:200]
        kid, frame_name = uuid.uuid4().hex, None
        f = request.files.get("frame")
        if f:
            if f.mimetype not in ("image/jpeg", "image/png"):
                return err("Frame must be a JPEG or PNG.")
            frame_name = kid + (".png" if f.mimetype == "image/png" else ".jpg")
            f.save(team_dir("frames") / frame_name)
        db().execute("INSERT INTO keyframes(id,video_id,time,note,frame_file) VALUES(?,?,?,?,?)", (kid, vid, t, note, frame_name))
        rev = bump()
        db().commit()
        return jsonify(keyframe=keyframe_json(db().execute("SELECT * FROM keyframes WHERE id=?", (kid,)).fetchone()), rev=rev), 201

    def team_keyframe(kid):
        row = db().execute(
            "SELECT k.* FROM keyframes k JOIN videos v ON v.id=k.video_id WHERE k.id=? AND v.team_code=?",
            (kid, g.user["team_code"])).fetchone()
        if not row:
            abort(404)
        return row

    @app.patch("/api/keyframes/<kid>")
    @staff_required
    def edit_keyframe(kid):
        team_keyframe(kid)
        shapes = clean_list((request.get_json(silent=True) or {}).get("shapes"))
        if shapes is None:
            return err("Bad shapes.")
        db().execute("UPDATE keyframes SET shapes=? WHERE id=?", (json.dumps(shapes), kid))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.delete("/api/keyframes/<kid>")
    @staff_required
    def del_keyframe(kid):
        k = team_keyframe(kid)
        if k["frame_file"]:
            rm(team_dir("frames") / k["frame_file"])
        db().execute("DELETE FROM keyframes WHERE id=?", (kid,))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.get("/media/frame/<kid>")
    @no_parents
    def media_frame(kid):
        k = team_keyframe(kid)
        if not k["frame_file"]:
            abort(404)
        return send_file(team_dir("frames") / k["frame_file"])

    @app.post("/api/videos/<vid>/tags")
    @staff_required
    def add_tag(vid):
        team_video(vid)
        j = request.get_json(silent=True) or {}
        if not event_def(j.get("type")):
            return err("Unknown event.")
        pid = j.get("playerId") or None
        if pid and not db().execute("SELECT 1 FROM players WHERE id=? AND team_code=?", (pid, g.user["team_code"])).fetchone():
            return err("Unknown player.")
        try:
            t = max(0.0, float(j.get("time", 0)))
        except (TypeError, ValueError):
            return err("Bad time.")
        tid = uuid.uuid4().hex
        db().execute("INSERT INTO video_tags(id,video_id,time,type,player_id) VALUES(?,?,?,?,?)", (tid, vid, t, j["type"], pid))
        rev = bump()
        db().commit()
        return jsonify(tag=tag_json(db().execute("SELECT * FROM video_tags WHERE id=?", (tid,)).fetchone()), rev=rev), 201

    @app.delete("/api/tags/<tid>")
    @staff_required
    def del_tag(tid):
        db().execute("DELETE FROM video_tags WHERE id=? AND video_id IN (SELECT id FROM videos WHERE team_code=?)",
                     (tid, g.user["team_code"]))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    # ---------------- tactics (staff write, players read via /api/state) ----------------
    @app.put("/api/tactics")
    @staff_required
    def save_tactic():
        j = request.get_json(silent=True) or {}
        name = str(j.get("name", "")).strip()[:80]
        markers, shapes, steps = clean_list(j.get("markers")), clean_list(j.get("shapes")), clean_steps(j.get("steps", []))
        if not name or markers is None or shapes is None or steps is None:
            return err("A name, markers and shapes are required.")
        tag = str(j.get("tag", "")).strip()[:40]
        try:
            view = int(j.get("view", 0))
            step_ms = int(j.get("stepMs", 1500))
        except (TypeError, ValueError):
            return err("Bad view or speed.")
        view = view if 0 <= view < len(g.sport["views"]) else 0
        step_ms = max(200, min(10000, step_ms))
        d, code = db(), g.user["team_code"]
        row = d.execute("SELECT id FROM tactics WHERE team_code=? AND name=?", (code, name)).fetchone()
        tid = row["id"] if row else uuid.uuid4().hex
        d.execute("INSERT INTO tactics(id,team_code,name,markers,shapes,tag,view_idx,step_ms,steps) VALUES(?,?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(team_code,name) DO UPDATE SET markers=excluded.markers, shapes=excluded.shapes, tag=excluded.tag, "
                  "view_idx=excluded.view_idx, step_ms=excluded.step_ms, steps=excluded.steps",
                  (tid, code, name, json.dumps(markers), json.dumps(shapes), tag, view, step_ms, json.dumps(steps)))
        rev = bump()
        d.commit()
        return jsonify(tactic=tactic_json(d.execute("SELECT * FROM tactics WHERE id=?", (tid,)).fetchone()), rev=rev)

    @app.delete("/api/tactics/<tid>")
    @staff_required
    def del_tactic(tid):
        db().execute("DELETE FROM tactics WHERE id=? AND team_code=?", (tid, g.user["team_code"]))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    # ---------------- schedule ----------------
    def event_json(eid):
        return events_state(only=eid)[0]

    def team_event(eid):
        row = db().execute("SELECT * FROM events WHERE id=? AND team_code=?", (eid, g.user["team_code"])).fetchone()
        if not row:
            abort(404)
        return row

    @app.post("/api/events")
    @staff_required
    def add_event():
        j = request.get_json(silent=True) or {}
        title = str(j.get("title", "")).strip()[:100]
        kind = j.get("kind")
        starts = str(j.get("startsAt", ""))[:16]
        if not title:
            return err("Give the event a title.")
        if kind not in ("Match", "Training"):
            return err("Type must be Match or Training.")
        try:
            datetime.strptime(starts, "%Y-%m-%dT%H:%M")
        except ValueError:
            return err("Pick a valid date and time.")
        eid = uuid.uuid4().hex
        db().execute("INSERT INTO events(id,team_code,title,kind,starts_at,location,notes) VALUES(?,?,?,?,?,?,?)",
                     (eid, g.user["team_code"], title, kind, starts,
                      str(j.get("location", "")).strip()[:100], str(j.get("notes", "")).strip()[:1000]))
        rev = bump()
        db().commit()
        return jsonify(event=event_json(eid), rev=rev), 201

    @app.delete("/api/events/<eid>")
    @staff_required
    def del_event(eid):
        db().execute("DELETE FROM events WHERE id=? AND team_code=?", (eid, g.user["team_code"]))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.put("/api/events/<eid>/rsvp")
    @role_required("Player", "Parent", message="Only players and parents answer RSVPs.")
    def rsvp(eid):
        team_event(eid)
        going = (request.get_json(silent=True) or {}).get("going")
        if not isinstance(going, bool):
            return err("going must be true or false.")
        db().execute("INSERT INTO rsvps(event_id,user_id,going) VALUES(?,?,?) "
                     "ON CONFLICT(event_id,user_id) DO UPDATE SET going=excluded.going", (eid, g.user["id"], int(going)))
        rev = bump()
        db().commit()
        return jsonify(event=event_json(eid), rev=rev)

    @app.put("/api/events/<eid>/attendance")
    @staff_required
    def attendance(eid):
        team_event(eid)
        ids = (request.get_json(silent=True) or {}).get("attended")
        if not isinstance(ids, list) or len(ids) > 500:
            return err("Bad attendance data.")
        valid = {r["id"] for r in db().execute("SELECT id FROM players WHERE team_code=?", (g.user["team_code"],))}
        db().execute("UPDATE events SET checked=1, attended=? WHERE id=?",
                     (json.dumps([i for i in dict.fromkeys(ids) if i in valid]), eid))
        rev = bump()
        db().commit()
        return jsonify(event=event_json(eid), rev=rev)

    @app.get("/api/schedule.ics")
    @login_required
    def schedule_ics():
        def esc(t):
            return (t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")
        stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Teamora//EN"]
        for e in db().execute("SELECT * FROM events WHERE team_code=? ORDER BY starts_at", (g.user["team_code"],)):
            start = datetime.strptime(e["starts_at"], "%Y-%m-%dT%H:%M")
            end = datetime.fromtimestamp(start.timestamp() + 90 * 60)
            out += ["BEGIN:VEVENT", f"UID:{e['id']}@teamora", f"DTSTAMP:{stamp}",
                    "DTSTART:" + start.strftime("%Y%m%dT%H%M%S"), "DTEND:" + end.strftime("%Y%m%dT%H%M%S"),
                    f"SUMMARY:{esc(e['kind'] + ': ' + e['title'])}", f"LOCATION:{esc(e['location'])}",
                    f"DESCRIPTION:{esc(e['notes'])}", "END:VEVENT"]
        out.append("END:VCALENDAR")
        return Response("\r\n".join(out) + "\r\n", mimetype="text/calendar",
                        headers={"Content-Disposition": "attachment; filename=teamora-schedule.ics"})

    # ---------------- notes: announcements / drills / scouting ----------------
    @app.post("/api/notes")
    @staff_required
    def add_note():
        j = request.get_json(silent=True) or {}
        kind, title = j.get("kind"), str(j.get("title", "")).strip()[:120]
        if kind not in NOTE_KINDS:
            return err("Unknown kind of note.")
        if not title:
            return err("Give it a title.")
        nid = uuid.uuid4().hex
        db().execute("INSERT INTO notes(id,team_code,kind,title,body,author,ts) VALUES(?,?,?,?,?,?,?)",
                     (nid, g.user["team_code"], kind, title, str(j.get("body", "")).strip()[:5000], g.user["display_name"], int(time.time() * 1000)))
        rev = bump()
        db().commit()
        return jsonify(note=note_json(db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()), rev=rev), 201

    @app.delete("/api/notes/<nid>")
    @staff_required
    def del_note(nid):
        db().execute("DELETE FROM notes WHERE id=? AND team_code=?", (nid, g.user["team_code"]))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    # ---------------- team chat with channels ----------------
    def my_channels():
        role = g.user["role"]
        keys = []
        if role != "Parent":
            keys.append("team")
        if role in STAFF:
            keys.append("coaches")
        if role in STAFF or role == "Parent":
            keys.append("parents")
        return keys

    def chat_name():
        u = g.user
        return f"{u['display_name']} (parent of {u['child']})" if u["role"] == "Parent" and u["child"] else u["display_name"]

    def chat_json(r):
        return {"id": r["id"], "sender": r["sender"], "role": r["role"], "text": r["text"], "ts": r["ts"]}

    @app.get("/api/chat/channels")
    @login_required
    def chat_channels():
        d, code, uid, out = db(), g.user["team_code"], g.user["id"], []
        for key in my_channels():
            last = d.execute("SELECT * FROM chat WHERE team_code=? AND channel=? ORDER BY id DESC LIMIT 1", (code, key)).fetchone()
            top = last["id"] if last else 0
            rd = d.execute("SELECT last_id FROM chat_reads WHERE user_id=? AND channel=?", (uid, key)).fetchone()
            if rd is None:        # first time here: everything that is already written counts as read
                d.execute("INSERT INTO chat_reads(user_id,channel,last_id) VALUES(?,?,?)", (uid, key, top))
                seen = top
            else:
                seen = rd["last_id"]
            unread = d.execute("SELECT COUNT(*) FROM chat WHERE team_code=? AND channel=? AND id>? AND (user_id IS NULL OR user_id<>?)",
                               (code, key, seen, uid)).fetchone()[0]
            out.append({"key": key, "name": CHANNELS[key], "unread": unread, "lastId": top,
                        "lastSender": last["sender"] if last else "", "lastText": last["text"][:120] if last else ""})
        d.commit()
        return jsonify(channels=out)

    @app.get("/api/chat")
    @login_required
    def chat_get():
        channel = request.args.get("channel", "team")
        if channel not in my_channels():
            return err("You cannot open this chat.", 403)
        after = request.args.get("after", 0, type=int)
        code, d = g.user["team_code"], db()
        if after <= 0:    # first load: the latest 200 messages
            rows = list(reversed(d.execute("SELECT * FROM chat WHERE team_code=? AND channel=? ORDER BY id DESC LIMIT 200", (code, channel)).fetchall()))
        else:
            rows = d.execute("SELECT * FROM chat WHERE team_code=? AND channel=? AND id>? ORDER BY id LIMIT 500", (code, channel, after)).fetchall()
        if request.args.get("read") == "1":       # the person is looking at this channel: mark it as read
            top = d.execute("SELECT COALESCE(MAX(id),0) FROM chat WHERE team_code=? AND channel=?", (code, channel)).fetchone()[0]
            d.execute("INSERT INTO chat_reads(user_id,channel,last_id) VALUES(?,?,?) "
                      "ON CONFLICT(user_id,channel) DO UPDATE SET last_id=MAX(last_id, excluded.last_id)", (g.user["id"], channel, top))
            d.commit()
        return jsonify(messages=[chat_json(r) for r in rows])

    @app.post("/api/chat")
    @login_required
    def chat_post():
        j = request.get_json(silent=True) or {}
        channel = j.get("channel", "team")
        if channel not in my_channels():
            return err("You cannot write in this chat.", 403)
        text = str(j.get("text", "")).strip()
        if not text:
            return err("Write something first.")
        if len(text) > 2000:
            return err("Message too long (max 2000 characters).")
        cur = db().execute("INSERT INTO chat(team_code,channel,user_id,sender,role,text,ts) VALUES(?,?,?,?,?,?,?)",
                           (g.user["team_code"], channel, g.user["id"], chat_name(), g.user["role"], text, int(time.time() * 1000)))
        db().commit()
        return jsonify(message=chat_json(db().execute("SELECT * FROM chat WHERE id=?", (cur.lastrowid,)).fetchone())), 201

    # ---------------- built Astro site ----------------
    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def site(path):
        if path.startswith(("api/", "media/")):
            abort(404)
        if not dist.is_dir():
            return ("Frontend not built yet. Run `npm run build` in frontend/ "
                    "(or use `npm run dev` while developing).", 503)
        if path == "" or (dist / path).is_dir():
            path = path.rstrip("/") + "/index.html"
        return send_from_directory(dist, path.lstrip("/"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=int(os.environ.get("PORT", 5000)))
