#!/usr/bin/env python3
"""Serves the creature pen and a live /state endpoint.

Local CLI liveness comes from ~/.copilot/session-state (lock files + events.jsonl mtime).
Cloud agents (Code Review, Coding Agent) come from the sessions.json snapshot.
"""
import json, os, time, glob, sys, shutil, sqlite3, re
from collections import Counter
from http.server import HTTPServer, SimpleHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
COPILOT_HOME = os.path.expanduser(os.environ.get("COPILOT_HOME", "~/.copilot"))
STATE_DIR = os.path.join(COPILOT_HOME, "session-state")
STORE_DB = os.path.join(COPILOT_HOME, "session-store.db")
SNAPSHOT = os.environ.get("PEN_SNAPSHOT", os.path.join(HERE, "sessions.json"))
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
WORKING_WINDOW = 20      # seconds since last event to count as "working"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, ValueError):
        return False
    except PermissionError:
        return True


def session_name(d):
    return read_workspace(d).get("name")


def read_workspace(d):
    meta = {}
    try:
        for line in open(os.path.join(d, "workspace.yaml")):
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip() or None
    except OSError:
        pass
    return meta


def dir_size(d):
    total = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def live_pid(d):
    """Return the pid holding this session open, or None."""
    for lock in glob.glob(os.path.join(d, "inuse.*.lock")):
        try:
            pid = int(os.path.basename(lock).split(".")[1])
        except (IndexError, ValueError):
            continue
        if pid_alive(pid):
            return pid
    return None


def turn_counts():
    try:
        con = sqlite3.connect(f"file:{STORE_DB}?mode=ro", uri=True, timeout=2)
        rows = con.execute("SELECT session_id, COUNT(*) FROM turns GROUP BY session_id").fetchall()
        con.close()
        return dict(rows)
    except sqlite3.Error:
        return {}


def list_sessions():
    turns = turn_counts()
    out = []
    for d in glob.glob(os.path.join(STATE_DIR, "*")):
        sid = os.path.basename(d)
        if not UUID_RE.match(sid) or not os.path.isdir(d):
            continue
        m = read_workspace(d)
        out.append(dict(
            id=sid, name=m.get("name"), cwd=m.get("cwd"), repository=m.get("repository"),
            branch=m.get("branch"), created_at=m.get("created_at"), updated_at=m.get("updated_at"),
            user_named=m.get("user_named") == "true", turns=turns.get(sid, 0),
            size=dir_size(d), open_pid=live_pid(d)))
    out.sort(key=lambda s: s["updated_at"] or "", reverse=True)
    return out


def delete_session(sid):
    if not UUID_RE.match(sid):
        return 400, "invalid id"
    d = os.path.join(STATE_DIR, sid)
    if not os.path.isdir(d):
        return 404, "not found"
    pid = live_pid(d)
    if pid:
        return 409, f"open in process {pid}"
    shutil.rmtree(d)
    try:
        con = sqlite3.connect(STORE_DB, timeout=5)
        with con:
            for t in ("turns", "checkpoints", "session_files", "session_refs",
                      "assistant_usage_events", "search_index"):
                con.execute(f"DELETE FROM {t} WHERE session_id = ?", (sid,))
            con.execute("DELETE FROM sessions WHERE id = ?", (sid,))
        con.close()
    except sqlite3.Error as e:
        return 200, f"deleted folder; index cleanup failed: {e}"
    # keep the creature snapshot consistent
    try:
        p = SNAPSHOT
        rows = [r for r in json.load(open(p)) if r["id"] != sid]
        json.dump(rows, open(p, "w"), indent=1)
    except (OSError, ValueError):
        pass
    return 200, "deleted"


def last_event_type(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 4096))
            tail = f.read().decode("utf-8", "ignore").strip().splitlines()
        for line in reversed(tail):
            try:
                return json.loads(line).get("type")
            except json.JSONDecodeError:
                continue
    except OSError:
        pass
    return None


def local_live():
    now = time.time()
    open_sessions = []
    for lock in glob.glob(os.path.join(STATE_DIR, "*", "inuse.*.lock")):
        try:
            pid = int(os.path.basename(lock).split(".")[1])
        except (IndexError, ValueError):
            continue
        if not pid_alive(pid):
            continue
        d = os.path.dirname(lock)
        ev = os.path.join(d, "events.jsonl")
        try:
            age = now - os.path.getmtime(ev)
        except OSError:
            age = 1e9
        last = last_event_type(ev)
        working = age < WORKING_WINDOW and last not in ("assistant.turn_end", "session.idle")
        open_sessions.append(dict(
            id=os.path.basename(d), name=session_name(d), pid=pid,
            idle_seconds=round(age), working=working, last_event=last))
    open_sessions.sort(key=lambda s: s["idle_seconds"])
    return open_sessions


def load_snapshot():
    with open(SNAPSHOT) as f:
        return json.load(f)


def state():
    rows = load_snapshot()
    counts = Counter(r["agent"] for r in rows)
    last_seen = {}
    for r in rows:
        last_seen[r["agent"]] = max(last_seen.get(r["agent"], ""), r["created_at"])
    live = local_live()
    agents = []
    for name in sorted(counts, key=lambda a: -counts[a]):
        recent = [r for r in rows if r["agent"] == name][-12:][::-1]
        a = dict(name=name, sessions=counts[name], last_seen=last_seen[name],
                 status="idle", open_sessions=[], recent=recent, live=False)
        if name == "Copilot CLI":
            a["live"] = True
            a["open_sessions"] = live
            a["status"] = "working" if any(s["working"] for s in live) else ("awake" if live else "idle")
        else:
            days = (time.time() - time.mktime(time.strptime(last_seen[name][:10], "%Y-%m-%d"))) / 86400
            a["status"] = "sleeping" if days > 30 else "idle"
        agents.append(a)
    return dict(agents=agents, generated=time.time())


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=HERE, **k)

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/state"):
            self.send_json(state())
        elif self.path.startswith("/sessions"):
            self.send_json(dict(sessions=list_sessions()))
        else:
            super().do_GET()

    def _guard(self):
        # custom header blocks cross-site form posts; server is loopback-only anyway
        if self.headers.get("X-Pen") != "1":
            self.send_json(dict(error="forbidden"), 403)
            return False
        return True

    def do_DELETE(self):
        if not self._guard():
            return
        m = re.match(r"^/sessions/([0-9a-f-]+)$", self.path)
        if not m:
            return self.send_json(dict(error="not found"), 404)
        code, msg = delete_session(m.group(1))
        self.send_json(dict(id=m.group(1), message=msg), code)

    def do_POST(self):
        if not self._guard():
            return
        if self.path != "/sessions/delete":
            return self.send_json(dict(error="not found"), 404)
        n = int(self.headers.get("Content-Length", 0))
        ids = json.loads(self.rfile.read(n) or b"{}").get("ids", [])
        results = [dict(id=i, code=c, message=m) for i in ids for c, m in [delete_session(i)]]
        self.send_json(dict(results=results))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"creature pen → http://localhost:{PORT}/")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
