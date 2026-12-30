"""Load test: how many teams can this machine serve?

    py tests/loadtest.py                      # 5, 10, 20, 40 teams
    py tests/loadtest.py --teams 10,30,60 --seconds 40 --threads 16

It starts its OWN throw-away server (temporary data folder, never your real data) - with waitress if it is installed,
otherwise with a similar pool of worker threads - registers teams (a coach + players that all keep the app open),
and lets every user do what the browser does: ask for updates every 2.5 s (state + chat), the coach saves something
every 30 s (which makes the whole team reload its data) and everybody writes a chat message about once a minute.
Prints the response times and says when it starts to struggle.  Needs:  pip install requests
"""
import argparse
import os
import random
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
POLL = 2.5


# ------------------------------------------------------------------ server (own process)
def serve(port, data, threads):
    sys.path.insert(0, str(BACKEND))
    import app as appmod
    flask_app = appmod.create_app(data, "/nonexistent")
    try:
        import waitress
        print("server: waitress", flush=True)
        waitress.serve(flask_app, host="127.0.0.1", port=port, threads=threads, _quiet=True)
        return
    except ImportError:
        pass
    from werkzeug.serving import BaseWSGIServer, WSGIRequestHandler

    class Quiet(WSGIRequestHandler):
        def log_request(self, *a, **k): pass

    class Pool(BaseWSGIServer):
        request_queue_size = 512
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.pool = ThreadPoolExecutor(threads)
        def process_request(self, request, client_address):
            self.pool.submit(self._work, request, client_address)
        def _work(self, request, client_address):
            try: self.finish_request(request, client_address)
            except Exception: self.handle_error(request, client_address)
            finally: self.shutdown_request(request)

    print("server: waitress not installed - using a worker pool of the same size", flush=True)
    Pool("127.0.0.1", port, flask_app, handler=Quiet).serve_forever()


# ------------------------------------------------------------------ simulated users
class User(threading.Thread):
    def __init__(self, base, session, is_coach, stats, stop):
        super().__init__(daemon=True)
        self.base, self.s, self.coach, self.stats, self.stop = base, session, is_coach, stats, stop
        self.rev, self.last = -1, 0
        self.hdr = {"Origin": base}

    def req(self, kind, method, path, **kw):
        t = time.perf_counter()
        try:
            r = self.s.request(method, self.base + path, headers=self.hdr, timeout=30, **kw)
            code = r.status_code
        except Exception:
            r, code = None, 0
        self.stats.append((kind, time.perf_counter() - t, code))
        return r if code == 200 else None

    def run(self):
        time.sleep(random.uniform(0, POLL))
        next_chat = time.time() + random.uniform(10, 60)
        next_save = time.time() + random.uniform(5, 30)
        while not self.stop.is_set():
            t0 = time.time()
            r = self.req("state", "GET", f"/api/state?rev={self.rev}")
            if r is not None:
                j = r.json()
                self.rev = j.get("rev", self.rev)
            self.req("channels", "GET", "/api/chat/channels")
            r = self.req("chat", "GET", f"/api/chat?channel=team&after={self.last}&read=1")
            if r is not None and r.json()["messages"]:
                self.last = r.json()["messages"][-1]["id"]
            if time.time() > next_chat:
                self.req("chat-write", "POST", "/api/chat", json={"channel": "team", "text": "hello team " + "x" * random.randint(5, 60)})
                next_chat = time.time() + random.uniform(40, 80)
            if self.coach and time.time() > next_save:
                self.req("save", "POST", "/api/notes", json={"kind": "Announcement", "title": "Training moved", "body": "see you at 18:00"})
                next_save = time.time() + 30
            self.stop.wait(max(0, POLL - (time.time() - t0)))


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))] if v else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--teams", default="5,10,20,40")
    ap.add_argument("--users", type=int, default=8, help="users with the app open per team (1 coach + players)")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--port", type=int, default=5099)
    ap.add_argument("--serve", nargs=2, metavar=("PORT", "DIR"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.serve:
        return serve(int(a.serve[0]), a.serve[1], a.threads)
    import requests

    levels = [int(x) for x in a.teams.split(",")]
    data = tempfile.mkdtemp(prefix="teamora-load-")
    srv = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--serve", str(a.port), data, "--threads", str(a.threads)])
    base = f"http://127.0.0.1:{a.port}"
    try:
        for _ in range(100):
            try: requests.get(base + "/api/me", timeout=1); break
            except Exception: time.sleep(0.2)
        print(f"machine: {os.cpu_count()} CPU threads, server worker threads: {a.threads}, {a.users} users per team\n")
        print(f"creating {max(levels)} teams ...", flush=True)
        sports = ["Floorball", "IceHockey", "Basketball", "Football", "Volleyball"]
        sessions = []        # per team: list of (session, is_coach)

        def make_team(i):
            hdr = {"Origin": base}
            c = requests.Session()
            r = c.post(base + "/api/register", headers=hdr, json={"username": f"coach{i}", "email": f"coach{i}@example.com", "password": "secret1", "role": "Coach", "team": f"Team {i}", "sport": sports[i % 5]})
            if r.status_code != 200: raise SystemExit(f"coach register failed: {r.text}")
            code = r.json()["user"]["teamCode"]
            pos = [p["code"] for p in c.get(base + "/api/state").json()["sport"]["positions"]]
            for k in range(15):                                      # a roster of 15 with some stats
                c.post(base + "/api/players", headers=hdr, json={"name": f"Player {i}-{k}", "number": k + 1, "position": pos[k % len(pos)]})
            members = [(c, True)]
            for k in range(a.users - 1):
                s = requests.Session()
                r = s.post(base + "/api/register", headers=hdr, json={"username": f"player{i}_{k}", "email": f"player{i}_{k}@example.com", "password": "secret1", "role": "Player", "display": f"Joiner {i}-{k}", "code": code, "number": 40 + k, "position": pos[k % len(pos)]})
                if r.status_code != 200: raise SystemExit(f"register failed: {r.text}")
                members.append((s, False))
            for n in range(5):
                c.post(base + "/api/notes", headers=hdr, json={"kind": "Announcement", "title": f"Note {n}", "body": "x" * 200})
            return members
        with ThreadPoolExecutor(4) as ex:
            sessions = list(ex.map(make_team, range(max(levels))))
        print("ready.\n")
        print(f"{'teams':>5} {'users':>6} {'req/s':>7} {'errors':>6} | {'p50':>6} {'p95':>6} {'p99':>7} {'max':>7}  (ms, all requests) | verdict")
        for n in levels:
            stats, stop = [], threading.Event()
            users = [User(base, s, coach, stats, stop) for team in sessions[:n] for s, coach in team]
            for u in users: u.start()
            time.sleep(a.seconds)
            stop.set()
            for u in users: u.join(timeout=35)
            warm = stats[len(users) * 2:]                         # skip the first requests (everybody loads the full state)
            lat = [x[1] * 1000 for x in warm]
            errs = sum(1 for x in warm if not 200 <= x[2] < 300)
            p50, p95, p99, mx = pct(lat, .5), pct(lat, .95), pct(lat, .99), max(lat or [0])
            ok = errs == 0 and p95 < 500
            print(f"{n:>5} {len(users):>6} {len(warm) / a.seconds:>7.0f} {errs:>6} | {p50:>6.0f} {p95:>6.0f} {p99:>7.0f} {mx:>7.0f}  | {'OK' if ok else 'SLOW' if errs == 0 else 'ERRORS'}", flush=True)
            codes = {}
            for k, l, c in warm:
                if not 200 <= c < 300: codes[(k, c)] = codes.get((k, c), 0) + 1
            if codes: print("        non-200:", codes)
            by = {}
            for k, l, c in warm: by.setdefault(k, []).append(l * 1000)
            print("        " + "   ".join(f"{k}: p95 {pct(v, .95):.0f}" for k, v in sorted(by.items())))
    finally:
        srv.terminate()


if __name__ == "__main__":
    main()
