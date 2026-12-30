"""Teamora backend: Flask + SQLite JSON API  (version 1.6; v1.3 = desktop version 0913).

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
import smtplib
import ssl
import shutil
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

from werkzeug.middleware.proxy_fix import ProxyFix
from flask.json.provider import DefaultJSONProvider
from flask import Flask, Response, abort, g, jsonify, request, send_file, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

import push
from subs import check_sub, court_state
from sports import SPORTS, apply_event, derive, is_goalie, sheet_for, sheet_kind, sport_info, sport_of, unit_problem

HEX32 = re.compile(r"^[0-9a-f]{32}$")      # ids that the browser may choose itself (offline live match)

ROOT = Path(__file__).resolve().parent
VIDEO_EXT = {".mp4", ".webm", ".ogv", ".mov", ".m4v", ".mkv"}   # browsers play mp4/webm best
MAX_SHAPES = 2000
SCHEMA_VERSION = 8
TERMS = "2026-12"                  # change when the terms or privacy policy change: everybody is asked again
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
  child TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS password_resets(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  code_hash TEXT NOT NULL, expires REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS push_subs(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
  prefs TEXT NOT NULL DEFAULT '{"chat":1,"notes":1,"schedule":1}', created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS players(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  name TEXT NOT NULL, number INTEGER NOT NULL, position TEXT NOT NULL, position2 TEXT,
  starter INTEGER NOT NULL DEFAULT 0, injured INTEGER NOT NULL DEFAULT 0,
  username TEXT,                           -- linked account (set when the player registers)
  units TEXT NOT NULL DEFAULT '',          -- "Line 1, Power play"
  photo TEXT, notes TEXT NOT NULL DEFAULT '', injury TEXT NOT NULL DEFAULT '', goal TEXT NOT NULL DEFAULT '',
  hand TEXT NOT NULL DEFAULT '',           -- dominant hand / foot / stick side: L, R or B (both)
  injured_until TEXT NOT NULL DEFAULT '',  -- ISO date the injury ends ('' = no end date given)
  extra_order INTEGER NOT NULL DEFAULT 0   -- place in the extra-attacker list (1 = first to come on), 0 = not in the list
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
  title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT '', ts INTEGER NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS note_reactions(
  note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  PRIMARY KEY(note_id, user_id)
);
CREATE TABLE IF NOT EXISTS event_comments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  text TEXT NOT NULL, ts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS matches(
  id TEXT PRIMARY KEY,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  name TEXT NOT NULL, ts INTEGER NOT NULL, finished INTEGER NOT NULL DEFAULT 0,
  events TEXT NOT NULL DEFAULT '[]',       -- JSON list of {id, clock, playerId, type}
  lineup TEXT NOT NULL DEFAULT ''          -- JSON list of the player ids that started (for substitutions)
);
CREATE TABLE IF NOT EXISTS chat(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  team_code TEXT NOT NULL REFERENCES teams(code) ON DELETE CASCADE,
  channel TEXT NOT NULL DEFAULT 'team',
  user_id INTEGER,
  sender TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL, ts INTEGER NOT NULL,   -- ts = epoch milliseconds
  edited INTEGER NOT NULL DEFAULT 0,       -- epoch ms of the last edit (0 = never edited)
  reply_to INTEGER                         -- id of the message this one answers
);
CREATE TABLE IF NOT EXISTS chat_hidden(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  msg_id INTEGER NOT NULL,
  PRIMARY KEY(user_id, msg_id)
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


def fin(x):
    x = float(x)
    return x if x - x == 0 else 0.0          # inf / nan -> 0


def same_name(a, b):
    """Loose match used to link accounts to roster players: 'Jan Novak' == 'novak'."""
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    if not a or not b:
        return False
    return " ".join(a.split()) == " ".join(b.split())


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
            shutil.copy2(db_path, db_path.with_name(f"teamora.v{max(version, 1)}-backup.db"))
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            if version < 2:
                migrate_v1(conn, uploads)          # builds the current schema directly
            else:
                if version < 3:
                    migrate_v2(conn)
                migrate_v3(conn)
                migrate_v4(conn)
                migrate_v5(conn)
                migrate_v6(conn)
        else:
            conn.executescript(SCHEMA)
        conn.executescript(INDEXES)
        conn.execute("PRAGMA journal_mode=WAL")          # readers and the writer do not block each other
        add_col(conn, "users", "terms TEXT NOT NULL DEFAULT ''")
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    finally:
        conn.close()


def migrate_v6(conn):
    """v1.9.4: web push subscriptions (a new table only)."""
    conn.executescript(SCHEMA)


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


INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users(lower(email)) WHERE email <> '';
"""


def add_col(conn, table, definition):
    name = definition.split()[0]
    if name not in [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")


def migrate_v3(conn):
    """Schema 3 (web v1.3-1.6) -> 4: e-mail addresses, password-reset codes, dominant hand/foot, injury end date."""
    add_col(conn, "users", "email TEXT NOT NULL DEFAULT ''")
    add_col(conn, "players", "hand TEXT NOT NULL DEFAULT ''")
    add_col(conn, "players", "injured_until TEXT NOT NULL DEFAULT ''")
    add_col(conn, "matches", "lineup TEXT NOT NULL DEFAULT ''")
    conn.executescript(SCHEMA)                       # creates password_resets
    conn.commit()


def migrate_v4(conn):
    """Schema 4 (web v1.3-1.9.1) -> 5: chat edit/reply/hide, pinned notes + reactions, event comments."""
    add_col(conn, "chat", "edited INTEGER NOT NULL DEFAULT 0")
    add_col(conn, "chat", "reply_to INTEGER")
    add_col(conn, "notes", "pinned INTEGER NOT NULL DEFAULT 0")
    conn.executescript(SCHEMA)                       # creates chat_hidden, note_reactions, event_comments
    conn.commit()


def migrate_v5(conn):
    """Schema 5 (web v1.9.2) -> 6: the extra-attacker order; goalies leave skater lines and skaters leave goalie lines."""
    add_col(conn, "players", "extra_order INTEGER NOT NULL DEFAULT 0")
    for p in conn.execute("SELECT p.id, p.position, p.units, t.sport FROM players p JOIN teams t ON t.code=p.team_code WHERE p.units != ''").fetchall():
        sp = sport_of(p["sport"])
        us = [x.strip() for x in p["units"].split(",") if x.strip()]
        keep = [u for u in us if unit_problem(sp, p["position"], [u]) is None]
        if keep != us:
            conn.execute("UPDATE players SET units=? WHERE id=?", (", ".join(keep), p["id"]))
    conn.commit()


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
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
PW_RE = re.compile(r"^[\w!\"#$%&'()*+,\-./:;<=>?@\[\\\]^`{|}~]+$")
PW_RULE = "Password: at least 6 characters - letters, digits and symbols like - _ . : ? ! (no spaces)."


def check_pw(pw):
    """None if the password is acceptable, else the message to show."""
    if len(pw) < 6 or len(pw) > 128 or not PW_RE.fullmatch(pw) or not re.search(r"[^\W_]", pw):
        return PW_RULE
    return None


def clean_email(v):
    v = str(v or "").strip()
    return v if len(v) <= 120 and EMAIL_RE.match(v) else None


def mail_settings(data_dir):
    """SMTP settings from <data>/mail.json (preferred) or TEAMORA_SMTP_* environment variables; None = not configured."""
    cfg = {}
    f = Path(data_dir) / "mail.json"
    if f.is_file():
        try:
            cfg = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
    env = lambda k, d="": os.environ.get("TEAMORA_SMTP_" + k, d)
    host = cfg.get("host") or env("HOST")
    if not host:
        return None
    user = cfg.get("user") or env("USER")
    return {"host": host, "port": int(cfg.get("port") or env("PORT") or 587), "user": user,
            "password": cfg.get("password") or env("PASSWORD"), "from": cfg.get("from") or env("FROM") or user,
            "security": (cfg.get("security") or env("SECURITY") or "starttls").lower()}


def send_mail(cfg, to, subject, body):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["from"], to, subject
    msg.set_content(body)
    if cfg["security"] == "ssl":
        s = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15, context=ssl.create_default_context())
    else:
        s = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
    with s:
        if cfg["security"] == "starttls":
            s.starttls(context=ssl.create_default_context())
        if cfg["user"]:
            s.login(cfg["user"], cfg["password"])
        s.send_message(msg)


def team_by_join(conn, code):
    return conn.execute("SELECT * FROM teams WHERE COALESCE(NULLIF(join_code,''),code)=?", (code,)).fetchone()


def create_app(data_dir=None, dist_dir=None):
    app = Flask(__name__)
    app.config["SEND_MAIL"] = send_mail      # tests replace this
    data = Path(data_dir or os.environ.get("TEAMORA_DATA", ROOT / "instance"))
    app.config["DATA_DIR"] = data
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
    with sqlite3.connect(data / "teamora.db") as c:          # columns added by the security update
        for table, col, spec in (("teams", "join_code", "TEXT NOT NULL DEFAULT ''"), ("teams", "staff_code", "TEXT NOT NULL DEFAULT ''"),
                                 ("users", "approved", "INTEGER NOT NULL DEFAULT 1"), ("users", "pending", "TEXT NOT NULL DEFAULT ''")):
            if col not in [r[1] for r in c.execute(f"PRAGMA table_info({table})")]:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {spec}")
    app.config["STRICT_JOIN"] = True       # players/parents need approval, assistants need their own code
    if os.environ.get("TEAMORA_PROXY") == "1":     # behind one reverse proxy / tunnel: see the real client address
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)

    class StrictJSON(DefaultJSONProvider):
        def loads(self, s, **kw):
            def number(v):
                x = float(v)
                if x - x != 0:
                    raise ValueError("not a finite number")
                return x
            return json.loads(s, parse_float=number, parse_constant=number)
    app.json = StrictJSON(app)

    @app.before_request
    def object_bodies_only():
        if request.is_json and not isinstance(request.get_json(silent=True), (dict, type(None))):
            return jsonify(error="Bad request."), 400

    def bad_input(e):
        app.logger.warning("bad input", exc_info=e)
        return jsonify(error="Bad request."), 400
    for kind in (TypeError, ValueError, OverflowError, sqlite3.InterfaceError, sqlite3.ProgrammingError):
        app.register_error_handler(kind, bad_input)

    @app.after_request
    def security_headers(r):
        r.headers.setdefault("X-Content-Type-Options", "nosniff")
        r.headers.setdefault("X-Frame-Options", "DENY")
        r.headers.setdefault("Referrer-Policy", "same-origin")
        return r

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
        row = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        # a session is tied to the password it was created with: changing / resetting the password logs the old sessions out
        if row is None or session.get("pwf") != row["password_hash"][-12:]:
            return None
        return row

    def start_session(row):
        session.clear()
        session["uid"] = row["id"]
        session["pwf"] = row["password_hash"][-12:]

    def waiting(u):
        return not u["approved"]

    def login_required(f):
        @wraps(f)
        def wrapper(*a, **kw):
            u = me()
            if u is None:
                return err("Not logged in.", 401)
            g.user = u
            g.team = db().execute("SELECT * FROM teams WHERE code=?", (u["team_code"],)).fetchone()
            g.sport = sport_of(g.team["sport"])
            if g.user["approved"] == 0 and request.endpoint not in ("delete_account", "export_data", "accept_terms"):
                return err("Waiting for your coach to approve you.", 403)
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
                "teamCode": u["team_code"], "child": u["child"], "email": u["email"], "terms": u["terms"] == TERMS}

    def bump():
        """Mark the team's data as changed (inside the caller's transaction) and return the new revision."""
        db().execute("UPDATE teams SET rev = rev + 1 WHERE code=?", (g.user["team_code"],))
        return db().execute("SELECT rev FROM teams WHERE code=?", (g.user["team_code"],)).fetchone()[0]

    def clean_list(v, limit=MAX_SHAPES):
        """Markers/shapes arrive from the browser: accept only a bounded list of dicts."""
        if not isinstance(v, list) or len(v) > limit or not all(isinstance(x, dict) for x in v):
            return None
        if len(json.dumps(v)) > 2_000_000:          # freehand lines carry many points: keep the total bounded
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
                st = {"xs": [fin(x) for x in xs], "ys": [fin(y) for y in ys]}
                for k in ("cx", "cy"):                       # optional bend of each movement path (control point, null = straight)
                    v = s.get(k)
                    if v is not None:
                        if not isinstance(v, list) or len(v) > 500:
                            return None
                        st[k] = [None if x is None else fin(x) for x in v]
                vv = s.get("via")                            # v1.9.4: several movable points per path (flat x,y,x,y ...; null = straight)
                if vv is not None:
                    if not isinstance(vv, list) or len(vv) > 500:
                        return None
                    st["via"] = []
                    for q in vv:
                        if q is None:
                            st["via"].append(None)
                        elif isinstance(q, list) and len(q) % 2 == 0 and len(q) <= 24:
                            st["via"].append([fin(x) for x in q])
                        else:
                            return None
                out.append(st)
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
        t = team_by_join(db(), code)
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
        if check_pw(pw):
            return err(check_pw(pw))
        email = clean_email(j.get("email"))
        if not email:
            return err("Please enter a valid email address.")
        if role not in ROLES:
            return err("Choose Coach, Assistant, Player or Parent.")
        if j.get("accept") is not True:
            return err("Please accept the terms and the privacy policy.")
        d = db()
        if d.execute("SELECT 1 FROM users WHERE username=?", (u,)).fetchone():
            return err("That username is already taken.", 409)
        if d.execute("SELECT 1 FROM users WHERE lower(email)=lower(?)", (email,)).fetchone():
            return err("That email address is already used by another account.", 409)

        child, pos1, pos2, number = "", None, None, 0
        strict = app.config["STRICT_JOIN"]
        if role == "Coach":
            sport = j.get("sport")
            if sport not in SPORTS:
                return err("Please choose your sport.")
            team = (str(j.get("team", "")).strip() or f"{u}'s team")[:60]
            code, display = new_code(d), u
        else:
            display = str(j.get("display", "")).strip()[:40]
            code = str(j.get("code", "")).strip().upper()
            if strict and role == "Assistant":
                trow = d.execute("SELECT * FROM teams WHERE staff_code=? AND staff_code<>''", (code,)).fetchone()
            else:
                trow = team_by_join(d, code)
            if not trow:
                return err("No team found with that code. Ask your coach for it.", 404)
            code = trow["code"]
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
        cur = d.execute("INSERT INTO users(username,password_hash,role,display_name,team_code,child,email) VALUES(?,?,?,?,?,?,?)",
                        (u, generate_password_hash(pw), role, display, code, child, email))
        d.execute("UPDATE users SET terms=? WHERE id=?", (TERMS, cur.lastrowid))
        if strict and role in ("Player", "Parent"):
            d.execute("UPDATE users SET approved=0, pending=? WHERE id=?", (json.dumps([pos1, pos2, number]), cur.lastrowid))
            d.execute("UPDATE teams SET rev = rev + 1 WHERE code=?", (code,))
        elif role == "Player":
            link_player(d, code, u, display, pos1, pos2, number)
        d.commit()
        start_session(d.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone())
        return jsonify(user=user_json(me()))

    def link_player(d, code, u, display, pos1, pos2, number):
            # show the new player in the roster (link an existing roster entry with the same name instead of duplicating it)
            ex = next((p for p in d.execute("SELECT * FROM players WHERE team_code=? AND username IS NULL", (code,))
                       if same_name(p["name"], display)), None)
            if ex:
                d.execute("UPDATE players SET username=?, position2=COALESCE(position2, ?) WHERE id=?", (u, pos2, ex["id"]))
            else:
                d.execute("INSERT INTO players(id,team_code,name,number,position,position2,username) VALUES(?,?,?,?,?,?,?)",
                          (uuid.uuid4().hex, code, display, number, pos1, pos2, u))
            d.execute("UPDATE teams SET rev = rev + 1 WHERE code=?", (code,))

    @app.post("/api/join/<username>")
    @head_required
    def decide(username):
        d, code = db(), g.user["team_code"]
        t = d.execute("SELECT * FROM users WHERE username=? AND team_code=? AND approved=0", (username, code)).fetchone()
        if t is None:
            return err("Unknown request.", 404)
        if (request.get_json(silent=True) or {}).get("approve") is True:
            d.execute("UPDATE users SET approved=1 WHERE id=?", (t["id"],))
            if t["role"] == "Player":
                link_player(d, code, t["username"], t["display_name"], *json.loads(t["pending"]))
        else:
            d.execute("DELETE FROM users WHERE id=?", (t["id"],))
        bump()
        d.commit()
        return jsonify(ok=True)

    @app.post("/api/team/new-codes")
    @head_required
    def new_codes():
        d = db()
        d.execute("UPDATE teams SET join_code=?, staff_code=? WHERE code=?", (new_code(d), new_code(d) + new_code(d)[:2], g.user["team_code"]))
        bump()
        d.commit()
        return jsonify(ok=True)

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
        if row and role in ROLES and row["role"] != role:        # only after the password is right
            return err(f"This is a {row['role'].lower()} account - switch the selector above.")
        failures.pop(k, None)
        start_session(row)
        return jsonify(user=user_json(row))

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/me")
    def whoami():
        u = me()
        return jsonify(user={**user_json(u), "pending": not u["approved"]} if u else None)

    # ---------------- state ----------------
    def units_list(s):
        return [x.strip() for x in (s or "").split(",") if x.strip()]

    def player_json(r, stats, staff, mine):
        """Private fields: coach notes only for staff; injury text and personal goal for staff and the player himself."""
        return {
            "id": r["id"], "name": r["name"], "number": r["number"], "position": r["position"], "position2": r["position2"] or "",
            "starter": bool(r["starter"]), "injured": bool(r["injured"]), "injuredUntil": r["injured_until"] if r["injured"] else "",
            "hand": r["hand"], "linked": bool(r["username"]), "me": mine,
            "units": units_list(r["units"]), "extraOrder": r["extra_order"], "hasPhoto": bool(r["photo"]),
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
        return u["role"] == "Player" and r["username"] == u["username"]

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
        cm = {}
        for c in d.execute("SELECT c.*, u.username, u.display_name, u.role, u.child FROM event_comments c JOIN users u ON u.id=c.user_id "
                           "JOIN events e ON e.id=c.event_id WHERE e.team_code=? ORDER BY c.id", (code,)):
            cm.setdefault(c["event_id"], []).append({"id": c["id"], "display": rsvp_name(c), "role": c["role"], "text": c["text"],
                                                     "ts": c["ts"], "mine": c["user_id"] == g.user["id"]})
        return [{"id": e["id"], "title": e["title"], "kind": e["kind"], "startsAt": e["starts_at"], "location": e["location"],
                 "notes": e["notes"], "rsvps": rs.get(e["id"], []), "comments": cm.get(e["id"], []),
                 "checked": bool(e["checked"]) if staff else False, "attended": json.loads(e["attended"]) if staff else []}
                for e in d.execute(q + " ORDER BY starts_at, rowid", args)]

    REACTIONS = ("up", "down", "heart", "laugh", "wow")

    def note_json(r, react=None):
        react = react or {}
        by, mine = {}, ""
        for who, uid, kind in react.get(r["id"], []):
            by.setdefault(kind, []).append(who)
            if uid == g.user["id"]:
                mine = kind
        return {"id": r["id"], "kind": r["kind"], "title": r["title"], "body": r["body"], "author": r["author"], "ts": r["ts"],
                "pinned": bool(r["pinned"]), "reactions": by, "mine": mine}

    def reactions_of(ids):
        out = {}
        if ids:
            for x in db().execute(f"SELECT nr.note_id, nr.user_id, nr.kind, u.display_name FROM note_reactions nr JOIN users u ON u.id=nr.user_id "
                                  f"WHERE nr.note_id IN ({','.join('?' * len(ids))}) ORDER BY u.display_name", ids):
                out.setdefault(x["note_id"], []).append((x["display_name"], x["user_id"], x["kind"]))
        return out

    def visible_kinds():
        role = g.user["role"]
        return ("Announcement", "Drill", "Scouting") if role in STAFF else ("Announcement",) if role == "Parent" else ("Announcement", "Drill")

    def starter_ids():
        return [p["id"] for p in db().execute("SELECT id FROM players WHERE team_code=? AND starter=1 AND injured=0 ORDER BY rowid",
                                              (g.user["team_code"],))]

    def court_of(r):
        """(config, positions, state) of a match for sports with substitutions, else None"""
        cfg = g.sport.get("subs")
        if not cfg:
            return None
        pos = {p["id"]: p["position"] for p in db().execute("SELECT id, position FROM players WHERE team_code=?", (g.user["team_code"],))}
        lineup = json.loads(r["lineup"]) if r["lineup"] else starter_ids()
        return cfg, pos, court_state(cfg, pos, [x for x in lineup if x in pos], json.loads(r["events"]))

    def score_of(events):
        """Scoreboard from the log. Most sports: running totals. Volleyball: points of the running set + the sets already played."""
        defs = {e["code"]: e for e in g.sport["events"]}
        us = them = 0
        sets = []
        for e in events:
            if e.get("type") == "SET" and g.sport.get("score") == "sets":
                sets.append({"us": us, "them": them})
                us = them = 0
                continue
            ev = defs.get(e.get("type"))
            if ev:
                us += ev.get("pts", 0)
                them += ev.get("opp", 0)
        out = {"us": us, "them": them, "mode": g.sport.get("score", "total")}
        if out["mode"] == "sets":
            out["sets"] = sets
            out["setsUs"] = sum(1 for x in sets if x["us"] > x["them"])
            out["setsThem"] = sum(1 for x in sets if x["them"] > x["us"])
        return out

    def match_json(r):
        evs = json.loads(r["events"])
        out = {"id": r["id"], "name": r["name"], "ts": r["ts"], "events": evs, "court": None, "score": score_of(evs),
               "emptyNet": empty_net_state(evs)}
        c = court_of(r)
        if c:
            cfg, _pos, st = c
            out["court"] = {"on": st["on"], "used": st["used"], "max": cfg.get("maxPerSet", cfg.get("max")), "set": st["set"],
                            "mode": cfg["mode"], "out": sorted(st["out_ever"]), "closed": sorted(st["closed"] | st["left"] | st["entered"])}
        return out

    def open_match():
        r = db().execute("SELECT * FROM matches WHERE team_code=? AND finished=0 ORDER BY ts DESC, rowid DESC LIMIT 1",
                         (g.user["team_code"],)).fetchone()
        return match_json(r) if r else None

    @app.get("/api/state")
    @login_required
    def state():
        # injuries with an end date heal by themselves when that day has passed
        if db().execute("SELECT 1 FROM players WHERE team_code=? AND injured=1 AND injured_until<>'' AND injured_until<? LIMIT 1",
                        (g.user["team_code"], date.today().isoformat())).fetchone():
            db().execute("UPDATE players SET injured=0, injured_until='' WHERE team_code=? AND injured=1 AND injured_until<>'' AND injured_until<?",
                         (g.user["team_code"], date.today().isoformat()))
            bump()
            db().commit()
            g.team = db().execute("SELECT * FROM teams WHERE code=?", (g.user["team_code"],)).fetchone()
        # ?rev=N lets the browser poll cheaply: nothing changed -> tiny answer
        known = request.args.get("rev", type=int)
        if known is not None and known == g.team["rev"]:
            return jsonify(unchanged=True, rev=g.team["rev"])
        d, code, role = db(), g.user["team_code"], g.user["role"]
        parent = role == "Parent"
        kinds = visible_kinds()
        notes = d.execute(f"SELECT * FROM notes WHERE team_code=? AND kind IN ({','.join('?' * len(kinds))}) ORDER BY pinned DESC, ts DESC, rowid DESC",
                          (code, *kinds)).fetchall()
        react = reactions_of([n["id"] for n in notes])
        jc = g.team["join_code"] or code
        extra = {}
        if role == "Coach":
            if not g.team["staff_code"]:
                sc = new_code(d) + new_code(d)[:2]
                d.execute("UPDATE teams SET staff_code=? WHERE code=?", (sc, code))
                d.commit()
            extra = {"staffCode": g.team["staff_code"] or sc,
                     "pending": [{"username": r["username"], "name": r["display_name"], "role": r["role"], "child": r["child"]}
                                 for r in d.execute("SELECT * FROM users WHERE team_code=? AND approved=0", (code,))]}
        return jsonify(
            **extra,
            rev=g.team["rev"],
            user=user_json(g.user),
            team={"code": jc, "name": g.team["name"], "sport": g.team["sport"], "onboarded": bool(g.team["onboarded"])},
            sport=sport_info(g.team["sport"]),
            players=players_state(),
            videos=[] if parent else videos_state(),
            tactics=[] if parent else [tactic_json(r) for r in d.execute("SELECT * FROM tactics WHERE team_code=? ORDER BY name", (code,))],
            events=events_state(),
            notes=[note_json(r, react) for r in notes],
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
    @staff_required
    def members():
        rows = db().execute("SELECT * FROM users WHERE team_code=? AND id<>? ORDER BY role, username",
                            (g.user["team_code"], g.user["id"])).fetchall()
        return jsonify(members=[{"username": r["username"], "displayName": r["display_name"], "role": r["role"], "child": r["child"],
                                 "canReset": can_reset(r)} for r in rows])

    def can_reset(target):
        """Head coach resets anybody in the team, an assistant only players and parents."""
        if target["id"] == g.user["id"] or target["team_code"] != g.user["team_code"]:
            return False
        return g.user["role"] == "Coach" or target["role"] in ("Player", "Parent")

    @app.post("/api/members/<username>/reset-password")
    @staff_required
    def reset_password(username):
        t = db().execute("SELECT * FROM users WHERE username=? AND team_code=?", (username, g.user["team_code"])).fetchone()
        if t is None:
            return err("Unknown player.", 404)
        if not can_reset(t):
            return err("You cannot reset this password.", 403)
        temp = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
        db().execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(temp), t["id"]))
        db().commit()
        return jsonify(password=temp, username=t["username"])

    @app.post("/api/password")
    @login_required
    def change_password():
        j = request.get_json(silent=True) or {}
        old, new = str(j.get("old", "")), str(j.get("new", ""))
        k = (request.remote_addr, g.user["username"].lower())
        recent = [t for t in failures.get(k, []) if time.time() - t < 300]
        if len(recent) >= 10:
            return err("Too many attempts. Try again in a few minutes.", 429)
        if not check_password_hash(g.user["password_hash"], old):
            failures[k] = recent + [time.time()]
            return err("Your current password is wrong.", 403)
        if check_pw(new):
            return err(check_pw(new))
        db().execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), g.user["id"]))
        db().commit()
        start_session(db().execute("SELECT * FROM users WHERE id=?", (g.user["id"],)).fetchone())   # stay logged in here
        failures.pop(k, None)
        return jsonify(ok=True)

    @app.post("/api/email")
    @login_required
    def set_email():
        """Add or change your own e-mail address (needs the current password)."""
        j = request.get_json(silent=True) or {}
        email = clean_email(j.get("email"))
        if not email:
            return err("Please enter a valid email address.")
        if not check_password_hash(g.user["password_hash"], str(j.get("password", ""))):
            return err("Your current password is wrong.", 403)
        d = db()
        if d.execute("SELECT 1 FROM users WHERE lower(email)=lower(?) AND id<>?", (email, g.user["id"])).fetchone():
            return err("That email address is already used by another account.", 409)
        d.execute("UPDATE users SET email=? WHERE id=?", (email, g.user["id"]))
        d.commit()
        return jsonify(email=email)

    resets = {}     # throttle: key -> [timestamps]

    def throttled(key, limit, window):
        recent = [t for t in resets.get(key, []) if time.time() - t < window]
        resets[key] = recent + [time.time()]
        return len(recent) >= limit

    @app.get("/api/forgot/status")
    def forgot_status():
        return jsonify(enabled=mail_settings(data) is not None)

    @app.post("/api/forgot")
    def forgot():
        """Send a 6-digit code to the account's e-mail address. The answer never reveals whether the address exists."""
        j = request.get_json(silent=True) or {}
        email = clean_email(j.get("email"))
        if not email:
            return err("Please enter a valid email address.")
        cfg = mail_settings(data)
        if cfg is None:
            return err("This server cannot send emails yet. Ask your head coach to reset your password (Roster -> Team members).", 503)
        if throttled(("ip", request.remote_addr), 20, 3600) or throttled(("mail", email.lower()), 5, 3600):
            return err("Too many attempts. Try again in a few minutes.", 429)
        u = db().execute("SELECT * FROM users WHERE lower(email)=lower(?)", (email,)).fetchone()
        if u:
            code = f"{secrets.randbelow(1000000):06d}"
            db().execute("INSERT OR REPLACE INTO password_resets(user_id,code_hash,expires,tries) VALUES(?,?,?,0)",
                         (u["id"], generate_password_hash(code), time.time() + 900))
            db().commit()
            try:
                app.config["SEND_MAIL"](cfg, email, "Teamora - your password reset code",
                    f"Hello {u['display_name']},\n\nyour Teamora reset code is: {code}\n\nIt works for 15 minutes. "
                    f"Your username is: {u['username']}\n\nIf you did not ask for this, ignore this email - your password stays the same.\n")
            except Exception:
                app.logger.exception("could not send the reset email")
                return err("The email could not be sent. Check the mail settings of the server.", 502)
        return jsonify(ok=True)

    @app.post("/api/forgot/confirm")
    def forgot_confirm():
        j = request.get_json(silent=True) or {}
        email, code, new = clean_email(j.get("email")), str(j.get("code", "")).strip(), str(j.get("password", ""))
        bad = "That code is wrong or has expired. Ask for a new one."
        if not email or throttled(("c", request.remote_addr), 30, 3600):
            return err(bad, 400)
        if check_pw(new):
            return err(check_pw(new))
        u = db().execute("SELECT * FROM users WHERE lower(email)=lower(?)", (email,)).fetchone()
        r = db().execute("SELECT * FROM password_resets WHERE user_id=?", (u["id"],)).fetchone() if u else None
        if not r or r["expires"] < time.time() or r["tries"] >= 5:
            return err(bad)
        if not check_password_hash(r["code_hash"], code):
            db().execute("UPDATE password_resets SET tries=tries+1 WHERE user_id=?", (u["id"],))
            db().commit()
            return err(bad)
        db().execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), u["id"]))
        db().execute("DELETE FROM password_resets WHERE user_id=?", (u["id"],))
        db().commit()
        return jsonify(ok=True, username=u["username"])

    @app.post("/api/terms")
    @login_required
    def accept_terms():
        d = db()
        d.execute("UPDATE users SET terms=? WHERE id=?", (TERMS, g.user["id"]))
        d.commit()
        return jsonify(ok=True)

    @app.get("/api/export")
    @login_required
    def export_data():
        """A copy of what is stored about the logged-in person only (GDPR access and portability)."""
        u, d = g.user, db()
        def rows(sql, *a):
            return [dict(r) for r in d.execute(sql, a)]
        account = {k: u[k] for k in u.keys() if k != "password_hash"}
        players = rows("SELECT * FROM players WHERE team_code=? AND username=?", u["team_code"], u["username"]) if u["approved"] else []
        for p in players:
            p["stats"] = rows("SELECT label, kind, vals FROM game_stats WHERE player_id=?", p["id"])
        r = jsonify(account=account, players=players,
                    chat=rows("SELECT channel, text, ts, edited FROM chat WHERE team_code=? AND user_id=?", u["team_code"], u["id"]),
                    eventComments=rows("SELECT event_id, text, ts FROM event_comments WHERE user_id=?", u["id"]),
                    attendance=rows("SELECT event_id, going FROM rsvps WHERE user_id=?", u["id"]),
                    reactions=rows("SELECT note_id, kind FROM note_reactions WHERE user_id=?", u["id"]))
        r.headers["Content-Disposition"] = 'attachment; filename="teamora-my-data.json"'
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.post("/api/account/delete")
    @login_required
    def delete_account():
        """The person deletes their own account (password required). A head coach deletes the whole team with it - this needs
        `deleteTeam: true` when other members would lose their team."""
        j = request.get_json(silent=True) or {}
        u, d = g.user, db()
        if not check_password_hash(u["password_hash"], str(j.get("password", ""))):
            return err("Wrong password.", 403)
        code = u["team_code"]
        if u["role"] == "Coach":
            others = d.execute("SELECT COUNT(*) FROM users WHERE team_code=? AND id<>?", (code, u["id"])).fetchone()[0]
            if others and not j.get("deleteTeam"):
                return err("You are the head coach: deleting your account deletes the team, its data and the accounts of its %d other member(s). "
                           "Confirm to continue." % others, 409)
            d.execute("DELETE FROM teams WHERE code=?", (code,))          # users, players, videos, ... follow by ON DELETE CASCADE
            d.execute("DELETE FROM chat WHERE team_code=?", (code,))
            d.commit()
            shutil.rmtree(uploads / code, ignore_errors=True)
        else:
            d.execute("UPDATE players SET username=NULL WHERE team_code=? AND username=?", (code, u["username"]))
            d.execute("DELETE FROM chat_hidden WHERE user_id=?", (u["id"],))
            d.execute("DELETE FROM chat WHERE team_code=? AND user_id=?", (code, u["id"]))
            d.execute("DELETE FROM users WHERE id=?", (u["id"],))
            d.execute("UPDATE teams SET rev = rev + 1 WHERE code=?", (code,))
            d.commit()
        session.clear()
        return jsonify(ok=True)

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
            if not out["injured"]:
                out["injured_until"] = ""
        if "hand" in j:
            if j["hand"] not in ("", "L", "R", "B", None):
                return None, "Unknown value for hand / foot."
            out["hand"] = j["hand"] or ""
        if "injuryDays" in j and out.get("injured", True):
            try:
                days = int(j["injuryDays"] or 0)
            except (TypeError, ValueError):
                return None, "Injury days must be a number."
            if not 0 <= days <= 730:
                return None, "Injury days must be 0-730."
            out["injured_until"] = (date.today() + timedelta(days=days)).isoformat() if days else ""
        if "units" in j:
            u = j["units"]
            valid = list(g.sport["units"]) + ([g.sport["rotation"]["unit"]] if g.sport.get("rotation") else [])
            if not isinstance(u, list) or any(x not in valid for x in u):
                return None, "Unknown line."
            for grp in g.sport.get("unit_groups", []):
                if sum(1 for x in grp if x in u) > 1:
                    return None, "A player can only be on one of: " + ", ".join(grp) + "."
            out["units"] = ", ".join(x for x in valid if x in u)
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

    def unit_rules(units, position, pid=None):
        """v1.9.3: goalie lines only for goalies, skater lines only for skaters, and every line has a hard cap (a full line refuses new players;
        players who are already on a line stay where they are)."""
        bad = unit_problem(g.sport, position, units)
        if bad:
            return bad
        caps = g.sport.get("unit_caps", {})
        if not any(u in caps for u in units):
            return None
        rows = db().execute("SELECT id, units FROM players WHERE team_code=?", (g.user["team_code"],)).fetchall()
        mine = set(units_list(next((r["units"] for r in rows if r["id"] == pid), "")))
        for u in units:
            if u in caps and u not in mine:
                n = sum(1 for r in rows if r["id"] != pid and u in units_list(r["units"]))
                if n >= caps[u]:
                    return f"{u} is full ({n}/{caps[u]}). Move someone out first."
        return None

    def extra_sync(pid):
        """Keep the order of the extra-attacker list: newcomers go to the end, leavers are cleared."""
        ex = g.sport.get("extra")
        if not ex:
            return
        d = db()
        row = d.execute("SELECT units, extra_order FROM players WHERE id=?", (pid,)).fetchone()
        inside = ex["unit"] in units_list(row["units"])
        if inside and not row["extra_order"]:
            top = d.execute("SELECT COALESCE(MAX(extra_order),0) FROM players WHERE team_code=?", (g.user["team_code"],)).fetchone()[0]
            d.execute("UPDATE players SET extra_order=? WHERE id=?", (top + 1, pid))
        elif not inside and row["extra_order"]:
            d.execute("UPDATE players SET extra_order=0 WHERE id=?", (pid,))

    @app.post("/api/extra-order")
    @staff_required
    def extra_order():
        """The coach puts the extra attackers in the order they come on: {ids: [first, second, ...]}."""
        ex = g.sport.get("extra")
        ids = (request.get_json(silent=True) or {}).get("ids")
        if not ex or not isinstance(ids, list) or len(set(ids)) != len(ids):
            return err("Nothing to reorder.")
        d, code = db(), g.user["team_code"]
        inside = {r["id"] for r in d.execute("SELECT id, units FROM players WHERE team_code=?", (code,)) if ex["unit"] in units_list(r["units"])}
        if set(ids) != inside:
            return err("The list must contain exactly the players of the extra-attacker line.", 409)
        for n, pid in enumerate(ids, 1):
            d.execute("UPDATE players SET extra_order=? WHERE id=? AND team_code=?", (n, pid, code))
        rev = bump()
        d.commit()
        return jsonify(players=players_state(), rev=rev)

    @app.post("/api/players")
    @staff_required
    def add_player():
        p, e = parse_player(request.get_json(silent=True) or {})
        if e:
            return err(e)
        demoted = False
        if "units" in p:
            bad = unit_rules(units_list(p["units"]), p["position"])
            if bad:
                return err(bad, 409)
        if p.get("position2") == p["position"]:
            p["position2"] = None
        if p.get("starter") and starter_count() >= starters_full():
            p["starter"], demoted = False, True    # same rule as the desktop app
        pid = uuid.uuid4().hex
        db().execute("INSERT INTO players(id,team_code,name,number,position,position2,starter,hand,units) VALUES(?,?,?,?,?,?,?,?,?)",
                     (pid, g.user["team_code"], p["name"], p["number"], p["position"], p.get("position2"), int(p.get("starter", False)), p.get("hand", ""),
                      p.get("units", "")))
        extra_sync(pid)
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
        if "units" in p:
            bad = unit_rules(units_list(p["units"]), position, pid)
            if bad:
                return err(bad, 409)
        elif "position" in p and g.sport["goalie_units"]:        # became a goalie / skater: leave the lines of the other kind
            keep = [u for u in units_list(row["units"]) if unit_problem(g.sport, position, [u]) is None]
            if keep != units_list(row["units"]):
                p["units"] = ", ".join(keep)
        if p:
            cols = ", ".join(f"{k}=?" for k in p)
            db().execute(f"UPDATE players SET {cols} WHERE id=?",
                         [int(v) if k in ("starter", "injured") else v for k, v in p.items()] + [pid])
        extra_sync(pid)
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
        j = request.get_json(silent=True) or {}
        mid = uuid.uuid4().hex
        cid = j.get("id")
        if cid is not None:                          # v1.9.4: a match made offline brings its own id, so sending it twice makes only one match
            if not isinstance(cid, str) or not HEX32.match(cid):
                return err("Bad id.")
            old = db().execute("SELECT team_code FROM matches WHERE id=?", (cid,)).fetchone()
            if old:
                if old["team_code"] != g.user["team_code"]:
                    return err("Bad id.", 409)
                return jsonify(match=match_json(team_match(cid)), rev=g.team["rev"]), 200
            mid = cid
        ts = int(time.time() * 1000)
        try:                                         # offline: keep the time the match was really started (never in the future)
            cts = int(j.get("ts"))
            if 946684800000 < cts <= ts:
                ts = cts
        except (TypeError, ValueError):
            pass
        db().execute("INSERT INTO matches(id,team_code,name,ts,lineup) VALUES(?,?,?,?,?)",
                     (mid, g.user["team_code"], name, ts, json.dumps(starter_ids())))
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
        if not ev:
            return err("Unknown event.")
        if ev.get("team"):
            p = None
        elif not p:
            return err("Select a player in the list first.")
        elif not ev.get(row_kind(p)):
            return err("That event does not apply to this player.")
        try:
            clock = max(0, int(j.get("clock", 0)))
        except (TypeError, ValueError):
            clock = 0
        events = json.loads(m["events"])
        if len(events) >= 5000:
            return err("Too many events in one match.")
        eid = j.get("id") or uuid.uuid4().hex
        if not isinstance(eid, str) or not HEX32.match(eid):
            return err("Bad id.")
        again = next((e for e in events if e["id"] == eid), None)
        if again:                                    # v1.9.4: the same offline entry arrived twice - answer as before, change nothing
            return jsonify(event=again, assists=[e for e in events if e.get("assistOf") == eid], score=score_of(events), rev=g.team["rev"]), 200
        aids = j.get("assistIds") or []
        item = {"id": eid, "clock": clock, "playerId": p["id"] if p else "", "type": ev["code"]}
        events.append(item)
        extra_items = []
        asst = g.sport.get("assist")
        want = j.get("assists") or []
        if want:
            if not asst or ev["code"] not in asst["for"] or not p:
                return err("This event has no assists.")
            if not isinstance(want, list) or len(set(want)) != len(want) or len(want) > asst["max"] or p["id"] in want:
                return err(f"Choose up to {asst['max']} different players for the assist.")
            ast_def = event_def("ast")
            if not isinstance(aids, list) or len(aids) > len(want) or not all(isinstance(x, str) and HEX32.match(x) for x in aids):
                return err("Bad id.")
            for n_, aid in enumerate(want):
                ap = db().execute("SELECT * FROM players WHERE id=? AND team_code=?", (aid, g.user["team_code"])).fetchone()
                if not ap or not ast_def or not ast_def.get(row_kind(ap)):
                    return err("That player cannot get an assist.")
                extra_items.append({"id": aids[n_] if n_ < len(aids) else uuid.uuid4().hex, "clock": clock, "playerId": aid, "type": "ast", "assistOf": item["id"]})
            if len(events) + len(extra_items) > 5000:
                return err("Too many events in one match.")
            events.extend(extra_items)
        db().execute("UPDATE matches SET events=? WHERE id=?", (json.dumps(events), mid))
        rev = bump()
        db().commit()
        return jsonify(event=item, assists=extra_items, score=score_of(events), rev=rev), 201

    @app.post("/api/matches/<mid>/injury")
    @staff_required
    def match_injury(mid):
        """A player gets injured during the match: he is marked as injured in the roster and the event is logged."""
        m = team_match(mid)
        if m["finished"]:
            return err("This match is already finished.", 409)
        j = request.get_json(silent=True) or {}
        p = db().execute("SELECT * FROM players WHERE id=? AND team_code=?", (j.get("playerId"), g.user["team_code"])).fetchone()
        if not p:
            return err("Select a player in the list first.")
        try:
            clock = max(0, int(j.get("clock", 0)))
        except (TypeError, ValueError):
            clock = 0
        note = str(j.get("note", "")).strip()[:200] or f"Injured in {m['name']}"
        db().execute("UPDATE players SET injured=1, injury=? WHERE id=?", (note, p["id"]))
        item = {"id": uuid.uuid4().hex, "clock": clock, "playerId": p["id"], "type": "INJ"}
        if append_event(m, item) is None:
            return err("Too many events in one match.")
        rev = bump()
        db().commit()
        return jsonify(match=match_json(team_match(mid)), players=players_state(), rev=rev), 201

    def append_event(m, item):
        events = json.loads(m["events"])
        if len(events) >= 5000:
            return None
        events.append(item)
        db().execute("UPDATE matches SET events=? WHERE id=?", (json.dumps(events), m["id"]))
        return events

    def empty_net_state(events):
        on = []
        for e in events:
            if e.get("type") == "EN":
                on.append(e["playerId"])
            elif e.get("type") == "ENB":
                on = []
        return on

    @app.post("/api/matches/<mid>/emptynet")
    @staff_required
    def empty_net(mid):
        """Floorball / ice hockey: pull the goalie. {action: 'pull'} sends the next player of the extra-attacker list on (a second pull sends
        the following one), {action: 'back'} puts the goalie back."""
        m = team_match(mid)
        ex = g.sport.get("extra")
        if m["finished"]:
            return err("This match is already finished.", 409)
        if not ex:
            return err("This sport has no empty net.", 400)
        j = request.get_json(silent=True) or {}
        try:
            clock = max(0, int(j.get("clock", 0)))
        except (TypeError, ValueError):
            clock = 0
        events = json.loads(m["events"])
        on = empty_net_state(events)
        if j.get("action") == "back":
            if not on:
                return err("The goalie is already on the ice.", 409)
            item = {"id": uuid.uuid4().hex, "clock": clock, "playerId": "", "type": "ENB"}
        elif j.get("action") == "pull":
            rows = db().execute("SELECT id, units, injured, extra_order FROM players WHERE team_code=? AND extra_order>0 ORDER BY extra_order",
                                (g.user["team_code"],)).fetchall()
            nxt = next((r for r in rows if not r["injured"] and ex["unit"] in units_list(r["units"]) and r["id"] not in on), None)
            if not nxt:
                return err("Nobody is left on the extra-attacker list (put players in the Extra attacker line in the roster).", 409)
            item = {"id": uuid.uuid4().hex, "clock": clock, "playerId": nxt["id"], "type": "EN"}
        else:
            return err("Unknown action.")
        if append_event(m, item) is None:
            return err("Too many events in one match.")
        rev = bump()
        db().commit()
        return jsonify(match=match_json(team_match(mid)), rev=rev), 201

    @app.post("/api/matches/<mid>/subs")
    @staff_required
    def substitution(mid):
        """Player `inId` replaces player `outId`. The rules of the sport (limits, libero, coming back) are checked here."""
        m = team_match(mid)
        if m["finished"]:
            return err("This match is already finished.", 409)
        if not g.sport.get("subs"):
            return err("This sport has no substitutions - players change on the fly (see Lines).", 400)
        j = request.get_json(silent=True) or {}
        o, i = j.get("outId"), j.get("inId")
        cfg, pos, st = court_of(m)
        if o not in pos or i not in pos:
            return err("Choose the player who goes off and the player who comes on.")
        inj = db().execute("SELECT injured FROM players WHERE id=?", (i,)).fetchone()
        if inj and inj["injured"]:
            return err("An injured player cannot come on.", 409)
        try:
            kind = check_sub(cfg, pos, st, o, i)
        except ValueError as e:
            return err(str(e), 409)
        rot = g.sport.get("rotation")
        if rot and kind == "libero" and pos.get(i) in rot["auto"]:
            # the libero only rotates with the players the coach put into the rotation (when nobody is tagged, anybody may)
            tagged = {r["id"] for r in db().execute("SELECT id, units FROM players WHERE team_code=?", (g.user["team_code"],))
                      if rot["unit"] in units_list(r["units"])}
            if tagged and o not in tagged:
                return err("The libero only rotates with the players in the rotation (see the roster).", 409)
        try:
            clock = max(0, int(j.get("clock", 0)))
        except (TypeError, ValueError):
            clock = 0
        item = {"id": uuid.uuid4().hex, "clock": clock, "playerId": i, "outId": o, "type": "SUB", "kind": kind, "set": st["set"]}
        if append_event(m, item) is None:
            return err("Too many events in one match.")
        rev = bump()
        db().commit()
        return jsonify(match=match_json(team_match(mid)), rev=rev), 201

    @app.post("/api/matches/<mid>/set")
    @staff_required
    def new_set(mid):
        """Volleyball: start the next set (substitution counters reset, the starting lineup is on the court again)."""
        m = team_match(mid)
        cfg = g.sport.get("subs")
        if m["finished"] or not cfg or cfg.get("mode") != "volleyball":
            return err("Sets only exist in volleyball.", 400)
        _c, _p, st = court_of(m)
        try:
            clock = max(0, int((request.get_json(silent=True) or {}).get("clock", 0)))
        except (TypeError, ValueError):
            clock = 0
        append_event(m, {"id": uuid.uuid4().hex, "clock": clock, "playerId": "", "type": "SET", "set": st["set"] + 1})
        rev = bump()
        db().commit()
        return jsonify(match=match_json(team_match(mid)), rev=rev), 201

    @app.delete("/api/matches/<mid>/events/<eid>")
    @staff_required
    def del_event_log(mid, eid):
        m = team_match(mid)
        events = [e for e in json.loads(m["events"]) if e["id"] != eid and e.get("assistOf") != eid]     # a goal takes its assists with it
        db().execute("UPDATE matches SET events=? WHERE id=?", (json.dumps(events), mid))
        rev = bump()
        db().commit()
        return jsonify(ok=True, score=score_of(events), rev=rev)

    @app.post("/api/matches/<mid>/finish")
    @staff_required
    def finish_match(mid):
        """Build every player's stat row from the logged events (like the desktop app) and save it as one game."""
        m = team_match(mid)
        if m["finished"]:
            return err("This match is already finished.", 409)
        events, d, saved = json.loads(m["events"]), db(), 0
        taken = {r[0] for r in d.execute("SELECT label FROM game_stats WHERE player_id IN (SELECT id FROM players WHERE team_code=?)", (g.user["team_code"],))}
        label, n = m["name"], 2
        while label in taken:                  # a second "vs Lions" must not replace the first one
            label, n = f"{m['name']} ({n})", n + 1
        for p in d.execute("SELECT * FROM players WHERE team_code=? ORDER BY rowid", (g.user["team_code"],)).fetchall():
            evs = [e for e in events if e["playerId"] == p["id"]]
            on_line = bool(g.sport["units"]) and any(u in g.sport["units"] for u in units_list(p["units"]))     # line sports: being on a line = in the squad
            if not evs and not p["starter"] and not on_line:
                continue
            kind = row_kind(p)
            if kind == "goalie" and not evs and not p["starter"]:
                continue                        # backup goalie who did not play
            sheet = sheet_for(g.sport, kind)
            vals = [0.0] * len(sheet["stats"])
            for e in evs:
                ev = event_def(e["type"])
                if ev and ev.get(kind):
                    vals = apply_event(sheet, vals, ev[kind])
            d.execute("INSERT INTO game_stats(player_id,label,vals,kind) VALUES(?,?,?,?)", (p["id"], label, json.dumps(derive(sheet, vals)), kind))
            saved += 1
        d.execute("UPDATE matches SET finished=1 WHERE id=?", (mid,))
        rev = bump()
        d.commit()
        return jsonify(players=players_state(), saved=saved, name=label, rev=rev)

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
            if sum(p.stat().st_size for p in team_dir("videos").iterdir()) > float(os.environ.get("TEAMORA_VIDEO_QUOTA_GB", "5")) * 1024 ** 3:
                rm(team_dir("videos") / name)
                db().commit()
                return err("Your team's video storage is full.", 413)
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

    @app.patch("/api/videos/<vid>")
    @staff_required
    def rename_video(vid):
        team_video(vid)
        title = str((request.get_json(silent=True) or {}).get("title", "")).strip()[:120]
        if not title:
            return err("Give the video a name.")
        db().execute("UPDATE videos SET title=? WHERE id=?", (title, vid))
        rev = bump()
        db().commit()
        return jsonify(ok=True, title=title, rev=rev)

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
            t = fin(request.form.get("time", 0))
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
        body = request.get_json(silent=True) or {}
        if "note" in body:                                  # edit the note of the keyframe
            if not isinstance(body["note"], str):
                return err("Bad note.")
            db().execute("UPDATE keyframes SET note=? WHERE id=?", (body["note"].strip()[:200], kid))
        if "shapes" in body or "note" not in body:
            shapes = clean_list(body.get("shapes"))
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
            t = max(0.0, fin(j.get("time", 0)))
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
        when = datetime.strptime(starts, "%Y-%m-%dT%H:%M").strftime("%d.%m. %H:%M")
        push_to(team_users(None, g.user["id"]), "schedule", "New " + ("match" if kind == "Match" else "training"), f"{title} · {when}", "Schedule")
        return jsonify(event=event_json(eid), rev=rev), 201

    @app.post("/api/events/<eid>/comments")
    @login_required
    def add_comment(eid):
        team_event(eid)
        text = str((request.get_json(silent=True) or {}).get("text", "")).strip()
        if not text:
            return err("Write something first.")
        if len(text) > 500:
            return err("Comment too long (max 500 characters).")
        if db().execute("SELECT COUNT(*) FROM event_comments WHERE event_id=?", (eid,)).fetchone()[0] >= 300:
            return err("Too many comments on this event.")
        db().execute("INSERT INTO event_comments(event_id,user_id,text,ts) VALUES(?,?,?,?)", (eid, g.user["id"], text, int(time.time() * 1000)))
        rev = bump()
        db().commit()
        return jsonify(event=event_json(eid), rev=rev), 201

    @app.delete("/api/events/<eid>/comments/<int:cid>")
    @login_required
    def del_comment(eid, cid):
        team_event(eid)
        row = db().execute("SELECT * FROM event_comments WHERE id=? AND event_id=?", (cid, eid)).fetchone()
        if not row:
            abort(404)
        if row["user_id"] != g.user["id"] and not is_staff():
            return err("You can only delete your own comments.", 403)
        db().execute("DELETE FROM event_comments WHERE id=?", (cid,))
        rev = bump()
        db().commit()
        return jsonify(event=event_json(eid), rev=rev)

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
        if kind == "Announcement":
            push_to(team_users(None, g.user["id"]), "notes", "New announcement", title, "Notes")
        return jsonify(note=note_json(db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()), rev=rev), 201

    @app.patch("/api/notes/<nid>")
    @staff_required
    def pin_note(nid):
        row = db().execute("SELECT * FROM notes WHERE id=? AND team_code=?", (nid, g.user["team_code"])).fetchone()
        if not row:
            abort(404)
        if row["kind"] != "Announcement":
            return err("Only announcements can be pinned.")
        db().execute("UPDATE notes SET pinned=? WHERE id=?", (1 if (request.get_json(silent=True) or {}).get("pinned") else 0, nid))
        rev = bump()
        db().commit()
        return jsonify(ok=True, rev=rev)

    @app.put("/api/notes/<nid>/react")
    @login_required
    def react_note(nid):
        row = db().execute("SELECT * FROM notes WHERE id=? AND team_code=?", (nid, g.user["team_code"])).fetchone()
        if not row or row["kind"] not in visible_kinds():
            abort(404)
        if row["kind"] != "Announcement":
            return err("Reactions are only for announcements.")
        kind = (request.get_json(silent=True) or {}).get("kind")
        if kind not in REACTIONS and kind is not None:
            return err("Unknown reaction.")
        d = db()
        cur = d.execute("SELECT kind FROM note_reactions WHERE note_id=? AND user_id=?", (nid, g.user["id"])).fetchone()
        if kind is None or (cur and cur["kind"] == kind):          # same reaction again = take it back
            d.execute("DELETE FROM note_reactions WHERE note_id=? AND user_id=?", (nid, g.user["id"]))
        else:
            d.execute("INSERT INTO note_reactions(note_id,user_id,kind) VALUES(?,?,?) ON CONFLICT(note_id,user_id) DO UPDATE SET kind=excluded.kind",
                      (nid, g.user["id"], kind))
        rev = bump()
        d.commit()
        return jsonify(note=note_json(row, reactions_of([nid])), rev=rev)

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
        out = {"id": r["id"], "sender": r["sender"], "role": r["role"], "text": r["text"], "ts": r["ts"],
               "mine": r["user_id"] == g.user["id"], "edited": r["edited"], "replyTo": None}
        if r["reply_to"]:
            o = db().execute("SELECT id, sender, text FROM chat WHERE id=? AND team_code=?", (r["reply_to"], r["team_code"])).fetchone()
            out["replyTo"] = {"id": o["id"], "sender": o["sender"], "text": o["text"][:140]} if o else {"id": 0, "sender": "", "text": ""}
        return out

    HIDDEN = "AND id NOT IN (SELECT msg_id FROM chat_hidden WHERE user_id=?)"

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
            unread = d.execute("SELECT COUNT(*) FROM chat WHERE team_code=? AND channel=? AND id>? AND (user_id IS NULL OR user_id<>?) "
                               "AND id NOT IN (SELECT msg_id FROM chat_hidden WHERE user_id=?)", (code, key, seen, uid, uid)).fetchone()[0]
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
            rows = list(reversed(d.execute(f"SELECT * FROM chat WHERE team_code=? AND channel=? {HIDDEN} ORDER BY id DESC LIMIT 200",
                                           (code, channel, g.user["id"])).fetchall()))
        else:
            rows = d.execute(f"SELECT * FROM chat WHERE team_code=? AND channel=? AND id>? {HIDDEN} ORDER BY id LIMIT 500",
                             (code, channel, after, g.user["id"])).fetchall()
        if request.args.get("read") == "1":       # the person is looking at this channel: mark it as read
            top = d.execute("SELECT COALESCE(MAX(id),0) FROM chat WHERE team_code=? AND channel=?", (code, channel)).fetchone()[0]
            d.execute("INSERT INTO chat_reads(user_id,channel,last_id) VALUES(?,?,?) "
                      "ON CONFLICT(user_id,channel) DO UPDATE SET last_id=MAX(last_id, excluded.last_id)", (g.user["id"], channel, top))
            d.commit()
        last = d.execute(f"SELECT id, text, edited FROM chat WHERE team_code=? AND channel=? {HIDDEN} ORDER BY id DESC LIMIT 200",
                         (code, channel, g.user["id"])).fetchall()
        ids = [r["id"] for r in last]
        edits = [{"id": r["id"], "text": r["text"], "edited": r["edited"]} for r in last if r["edited"]]
        return jsonify(messages=[chat_json(r) for r in rows], ids=ids, edits=edits)      # ids: what still exists (so deleted messages vanish for everybody)

    @app.delete("/api/chat/<int:mid>")
    @login_required
    def chat_delete(mid):
        row = db().execute("SELECT * FROM chat WHERE id=? AND team_code=?", (mid, g.user["team_code"])).fetchone()
        if row is None or row["channel"] not in my_channels():
            return err("Unknown message.", 404)
        if row["user_id"] != g.user["id"] and not is_staff():
            return err("You can only delete your own messages.", 403)
        db().execute("DELETE FROM chat WHERE id=?", (mid,))
        db().commit()
        return jsonify(ok=True)

    @app.patch("/api/chat/<int:mid>")
    @login_required
    def chat_edit(mid):
        row = db().execute("SELECT * FROM chat WHERE id=? AND team_code=?", (mid, g.user["team_code"])).fetchone()
        if row is None or row["channel"] not in my_channels():
            return err("Unknown message.", 404)
        if row["user_id"] != g.user["id"]:
            return err("You can only edit your own messages.", 403)
        text = str((request.get_json(silent=True) or {}).get("text", "")).strip()
        if not text:
            return err("Write something first.")
        if len(text) > 2000:
            return err("Message too long (max 2000 characters).")
        db().execute("UPDATE chat SET text=?, edited=? WHERE id=?", (text, int(time.time() * 1000), mid))
        db().commit()
        return jsonify(message=chat_json(db().execute("SELECT * FROM chat WHERE id=?", (mid,)).fetchone()))

    @app.post("/api/chat/<int:mid>/hide")
    @login_required
    def chat_hide(mid):
        """'Remove for me': the message stays for everybody else."""
        row = db().execute("SELECT * FROM chat WHERE id=? AND team_code=?", (mid, g.user["team_code"])).fetchone()
        if row is None or row["channel"] not in my_channels():
            return err("Unknown message.", 404)
        db().execute("INSERT OR IGNORE INTO chat_hidden(user_id,msg_id) VALUES(?,?)", (g.user["id"], mid))
        db().commit()
        return jsonify(ok=True)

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
        reply = j.get("replyTo")
        if reply is not None:
            ok = db().execute("SELECT 1 FROM chat WHERE id=? AND team_code=? AND channel=?", (reply, g.user["team_code"], channel)).fetchone()
            reply = reply if ok else None
        cur = db().execute("INSERT INTO chat(team_code,channel,user_id,sender,role,text,ts,reply_to) VALUES(?,?,?,?,?,?,?,?)",
                           (g.user["team_code"], channel, g.user["id"], chat_name(), g.user["role"], text, int(time.time() * 1000), reply))
        db().commit()
        audience = {"team": ("Coach", "Assistant", "Player"), "coaches": STAFF, "parents": STAFF + ("Parent",)}[channel]
        push_to(team_users(audience, g.user["id"]), "chat", {"team": "Team chat", "coaches": "Coaches chat", "parents": "Parents chat"}[channel],
                f"{chat_name()}: {text}", "Team chat")
        return jsonify(message=chat_json(db().execute("SELECT * FROM chat WHERE id=?", (cur.lastrowid,)).fetchone())), 201

    # ---------------- web push notifications (v1.9.4) ----------------
    vapid = push.vapid_keys(data)

    def push_sender():
        return app.config.get("PUSH_SENDER") or (push.default_sender(vapid[0]) if vapid and push.webpush else None)

    def team_users(roles=None, exclude=None):
        rows = db().execute("SELECT id, role FROM users WHERE team_code=? AND approved=1", (g.user["team_code"],)).fetchall()
        return [r["id"] for r in rows if (roles is None or r["role"] in roles) and r["id"] != exclude]

    def push_to(user_ids, category, title, body, tab):
        push.notify(data / "teamora.db", user_ids, category, {"title": title, "body": body[:140], "tab": tab, "tag": f"{category}-{tab}"},
                    push_sender(), sync=bool(app.config.get("PUSH_SYNC")))

    B64URL = re.compile(r"^[A-Za-z0-9_-]+=*$")

    def clean_prefs(v):
        v = v if isinstance(v, dict) else {}
        return {k: 1 if v.get(k, 1) else 0 for k in push.CATEGORIES}

    @app.get("/api/push/key")
    @login_required
    def push_key():
        on = bool(vapid and push_sender())
        return jsonify(enabled=on, key=vapid[1] if on else "")

    @app.get("/api/push/prefs")
    @login_required
    def push_get_prefs():
        r = db().execute("SELECT prefs FROM push_subs WHERE endpoint=? AND user_id=?", (request.args.get("endpoint", ""), g.user["id"])).fetchone()
        return jsonify(subscribed=bool(r), prefs=clean_prefs(json.loads(r["prefs"])) if r else dict(push.DEFAULT_PREFS))

    @app.post("/api/push/subscribe")
    @login_required
    def push_subscribe():
        j = request.get_json(silent=True) or {}
        ep, keys = j.get("endpoint"), j.get("keys") or {}
        p256, auth = keys.get("p256dh"), keys.get("auth")
        if not (isinstance(ep, str) and ep.startswith("https://") and len(ep) <= 1000):
            return err("Bad notification address.")
        if not all(isinstance(x, str) and 16 <= len(x) <= 200 and B64URL.match(x) for x in (p256, auth)):
            return err("Bad notification keys.")
        prefs = clean_prefs(j.get("prefs"))
        d = db()
        mine = d.execute("SELECT id FROM push_subs WHERE user_id=? AND endpoint<>? ORDER BY id", (g.user["id"], ep)).fetchall()
        for old in mine[: max(0, len(mine) - 11)]:          # at most 12 devices per person: the oldest ones go
            d.execute("DELETE FROM push_subs WHERE id=?", (old["id"],))
        d.execute("INSERT INTO push_subs(user_id,endpoint,p256dh,auth,prefs,created) VALUES(?,?,?,?,?,?) "
                  "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, p256dh=excluded.p256dh, auth=excluded.auth, prefs=excluded.prefs",
                  (g.user["id"], ep, p256, auth, json.dumps(prefs), int(time.time() * 1000)))
        d.commit()
        return jsonify(ok=True, prefs=prefs), 201

    @app.put("/api/push/prefs")
    @login_required
    def push_set_prefs():
        j = request.get_json(silent=True) or {}
        prefs = clean_prefs(j.get("prefs"))
        cur = db().execute("UPDATE push_subs SET prefs=? WHERE endpoint=? AND user_id=?", (json.dumps(prefs), j.get("endpoint", ""), g.user["id"]))
        db().commit()
        if not cur.rowcount:
            abort(404)
        return jsonify(ok=True, prefs=prefs)

    @app.post("/api/push/unsubscribe")
    @login_required
    def push_unsubscribe():
        db().execute("DELETE FROM push_subs WHERE endpoint=? AND user_id=?", ((request.get_json(silent=True) or {}).get("endpoint", ""), g.user["id"]))
        db().commit()
        return jsonify(ok=True)

    @app.post("/api/push/test")
    @login_required
    def push_test():
        send = push_sender()
        if not send:
            return err("Notifications are not available on this server.", 409)
        r = db().execute("SELECT * FROM push_subs WHERE endpoint=? AND user_id=?", ((request.get_json(silent=True) or {}).get("endpoint", ""), g.user["id"])).fetchone()
        if not r:
            abort(404)
        code = send(r["endpoint"], r["p256dh"], r["auth"], json.dumps({"title": "Teamora", "body": "Notifications work on this device.", "tab": "", "tag": "test"}))
        if code in (404, 410):
            db().execute("DELETE FROM push_subs WHERE id=?", (r["id"],))
            db().commit()
        return jsonify(ok=200 <= code < 300, status=code)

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
        resp = send_from_directory(dist, path.lstrip("/"))
        if path in ("sw.js", "manifest.webmanifest"):   # must never be stale, or app updates would not reach phones
            resp.headers["Cache-Control"] = "no-cache"
        if path == "sw.js":
            resp.headers["Service-Worker-Allowed"] = "/"
        return resp

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=int(os.environ.get("PORT", 5000)))
