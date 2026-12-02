# Teamora (web) - version 1.3

Team management for coaches, assistants, players and parents: roster & stats (separate goalkeeper sheets, automatic points),
video keyframes + tagged moments, an animated tactical board, live match logging, schedule with attendance, notes and team chat
in channels. Port of the C# Windows Forms desktop app (0913 / v1.3) to the web.

* **backend/** - Python (Flask + SQLite) JSON API. Accounts, shared team data, video + frame storage.
* **frontend/** - Astro site with React islands (login page, app shell, drawing canvas).

```
Browser ──► Astro pages (React islands) ──► /api/*, /media/*  ──► Flask ──► SQLite + uploads/
```

## How it works

* A **coach** creates an account, picks the sport and gets a **6-character team code** (shown in the sidebar).
* **Assistants**, **players** (number + positions) and **parents** (child's name) register with that code. Parents only see roster, schedule, announcements and the parents chat.
* The coach edits roster, stats, videos, tactics and schedule. Players are **read-only** (the server enforces
  it, not just the buttons) but can answer **RSVPs** and use the **team chat**.
* Everyone's screen **updates by itself** within a couple of seconds (no reload needed).
* One server holds the data for everybody - the "shared data folder" setting of the desktop app is not needed.

## Run it (development)

Two terminals.

```bash
# 1) backend  (http://127.0.0.1:5000)
cd backend
python -m pip install -r requirements.txt           # Windows: py -m pip ...
python app.py                                        # Windows: py app.py

# 2) frontend (http://localhost:4321)  <- open this one
cd frontend
npm install                                          # PowerShell blocked? use npm.cmd
npm run dev
```

`npm run dev` forwards `/api` and `/media` to Flask, so the browser only sees one origin.

## Run it (single process)

```bash
cd frontend && npm install && npm run build      # creates frontend/dist
cd ../backend && python app.py                    # serves API *and* the built site on :5000
```

For a real server use a production WSGI server, e.g. `pip install gunicorn && gunicorn -w 2 app:app`,
put it behind HTTPS (nginx/Caddy) and set `TEAMORA_HTTPS=1` so the session cookie is `Secure`.
Players on other devices just open the server's address - nothing to install for them.

## Stat sheets (goals + assists = points, goalkeepers apart)

The coach types **basic numbers** in *Add game stats*; everything that can be calculated is filled in **automatically**
(grey columns): `PTS = Goals + Assists` (floorball, ice hockey), `SA = Saves + GA` and `SV% = Saves / SA` for goalkeepers.
**Goalkeepers have their own sheet** (own table in the roster, own section in the dialog, profile and leaders) in football,
floorball and ice hockey - a player counts as a goalkeeper when his *main* position is the goalie position.
Totals recompute the percentages from the summed columns. The server applies the same formulas (`backend/sports.py`),
so the numbers are right even if someone edits the data another way.

The old "import stats from a picture" (Claude API) was **removed in the desktop 0913 version**, so it is gone here too -
no `ANTHROPIC_API_KEY` is needed any more.

## Upgrading from the first web version (v1.1)

Just start the new backend. If it finds a v1.1 database it **upgrades it automatically**: every old account becomes
the **Coach** of its own team (same username and password, new team code), and its players, videos, keyframes and
tactics move with it. A copy of the old database is kept as `backend/instance/teamora.v1-backup.db`.

## Upgrading from v1.2

Start the new backend: the database is upgraded automatically (schema 2 -> 3: new roles Assistant/Parent, second position,
injuries, lines, tags, notes, chat channels ...). A copy of the old database is kept as `backend/instance/teamora.v2-backup.db`.
Rebuild the frontend afterwards (`npm run build`). Tactics saved in v1.2 keep their drawings but were drawn on the old
court graphics, so players may sit slightly off on the new court pictures.

## Where your data lives

`backend/instance/` (change with `TEAMORA_DATA=/path`): `teamora.db` (SQLite), `uploads/<team code>/videos|frames/`,
and `secret.key` (signs login cookies - keep it private, back it up with the rest).

## Desktop app -> web: what maps to what

| C# (desktop v1.2)                    | Web                                                                    |
|--------------------------------------|------------------------------------------------------------------------|
| `LoginForm`, `UserStore`, team code  | `Login.tsx`, `/api/login`, `/api/register` (scrypt hashes, roles)      |
| `team.json`, `chat.json`, `rsvp.json`| SQLite tables (`backend/app.py`)                                       |
| shared data folder + polling         | one server + `/api/state?rev=` polling (`Main.tsx`)                    |
| `Sports.cs` (+ stat columns)         | `backend/sports.py` (sent to the browser with `/api/state`)            |
| `MainForm.Players.cs`                | `Players.tsx` (roster table with totals, own row highlighted)          |
| `MainForm.Match.cs`                  | `Match.tsx` + `/api/matches/*` (events stored on the server)           |
| `MainForm.Video.cs`, `WmpHost`       | `Videos.tsx`: `<video>`, served to the whole team with seeking         |
| `MainForm.Tactics.cs`                | `Tactics.tsx` (players: look only)                                     |
| `MainForm.Schedule/Notes/Chat.cs`    | `Schedule.tsx` (attendance), `Notes.tsx`, `Chat.tsx` (channels)        |
| `AnnotationCanvas` (+ `ReadOnly`)    | `AnnotationCanvas.tsx` (`readOnly` prop)                               |
| `Ui.cs` theme                        | `frontend/src/styles/global.css`                                       |

## Good to know

* **Video formats:** browsers play **mp4 (H.264)** and **webm**. avi/wmv won't play - convert them first
  (`ffmpeg -i in.avi -c:v libx264 -c:a aac out.mp4`). mkv works only if its codecs are browser-friendly.
  Unlike the desktop app, videos are uploaded to the server, so players can watch them from any device.
* **Security built in:** hashed passwords, team-level data isolation and role checks on every endpoint, upload type checks,
  `SameSite=Lax` cookies plus an Origin check against cross-site requests, login throttling (10 failures / 5 min,
  kept in memory per process).
* **Not included (ideas):** password reset, per-video size quotas, installable phone app (PWA).

## Tests

```bash
cd backend
python tests/test_api.py          # roles, permissions, stat sheets + derived columns, live match, schedule, chat channels ...
python tests/test_migration.py    # real v1.1 and v1.2 databases upgrade with accounts, players, videos and files intact
```
