# Copilot Agents Dashboard

A local, dependency-free dashboard for your GitHub Copilot agents and sessions.

- **Creature pen** — every Copilot agent (CLI, Code Review, Coding Agent) is a pixel-art
  creature that wanders around, levels up with session count, and visibly *works* when a
  real CLI session is active on your machine.
- **Sessions manager** — browse, search, sort and delete your local Copilot CLI sessions.
- **Charts** — a static bar chart / weekly timeline of sessions per agent.

| Pen | Sessions |
| --- | --- |
| ![creature pen](docs/pen.png) | ![sessions manager](docs/sessions.png) |

> Screenshots use generated demo data, not real sessions.

## Requirements

- macOS or Linux with Python 3.9+ (standard library only — no `pip install`)
- GitHub Copilot CLI, so `~/.copilot/session-state` and `~/.copilot/session-store.db` exist

## Quick start

```bash
python3 server.py            # http://localhost:8765/
python3 server.py 9000       # custom port
```

Open <http://localhost:8765/>. The page polls `/state` every 2 seconds, so creatures react
within a couple of seconds of a CLI session starting or finishing a turn.

## How it works

### Creatures (`index.html` + `server.py`)

| Agent | Look | Liveness |
| --- | --- | --- |
| Copilot CLI | green, terminal prompt on its belly | **real-time** from `~/.copilot/session-state` |
| Copilot Code Review | purple, glasses | from `sessions.json` snapshot |
| Copilot Coding Agent | blue, hard hat | from `sessions.json` snapshot |

States:

- `working` — a CLI session has a live lock *and* its `events.jsonl` changed in the last 20 s
  and the last event isn't a turn end. Arms wave, ⚙… appears.
- `awake` — CLI sessions are open but idle.
- `idle` — nothing open.
- `sleeping` — cloud agents with no session in the last 30 days (z z z).

Size/level is `floor(log2(sessions + 1))`. Click a creature for a side panel with its open
sessions (pid, last event, idle time) and recent history.

Local liveness detection:

1. Each session folder `~/.copilot/session-state/<uuid>/` holds `inuse.<pid>.lock` while a CLI
   process has it open. The server checks the pid is still alive, so stale locks are ignored.
2. `events.jsonl` mtime + its last event type decide *working* vs *awake*.
3. `workspace.yaml` supplies the session name, cwd, repository and branch.

Cloud agents (Code Review / Coding Agent) are only reachable through Copilot's own cross-session
store, which isn't available to a plain script, so they come from a snapshot file.

### Sessions manager

The **Sessions** tab (also reachable at `/#sessions`) lists every local session with name,
repository/branch, directory, turn count, size on disk, and timestamps.

- Search across name, repo, cwd, branch and id
- Filters: all · named only · unnamed only · no turns · open now
- Click column headers to sort; select-all applies to the filtered rows
- **Click a row** to open the session: full transcript (your prompts, Copilot's replies, which
  tools it called), models used, files touched, and a `copilot --resume` hint. From there,
  **delete this session** or **← back** (or `Esc`) to return to the list
- Delete one row (✕) or many (checkboxes → **delete selected**); a confirmation lists what will go

Deleting a session:

- removes `~/.copilot/session-state/<uuid>/`
- removes its rows from `session-store.db` (`sessions`, `turns`, `checkpoints`, `session_files`,
  `session_refs`, `assistant_usage_events`, `search_index`)
- drops it from `sessions.json` so the creatures stay consistent
- is **refused** (HTTP 409) for sessions currently open in a running CLI — close that terminal first
- cannot be undone, and does not touch sessions synced to your GitHub account (use the CLI's
  `/session delete` for "local and synced")

### Charts (`build.py` → `dashboard.html`)

```bash
python3 build.py && open dashboard.html
```

Renders a self-contained HTML page: sessions per agent, a stacked weekly timeline, and an
expandable recent-sessions table per agent.

## HTTP API

All endpoints are served on `127.0.0.1` only.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/state` | Agents with status, counts, open sessions, recent sessions |
| `GET` | `/sessions` | All local sessions with metadata and `open_pid` |
| `GET` | `/sessions/<uuid>` | One session: metadata, models, tool counts, files, transcript |
| `DELETE` | `/sessions/<uuid>` | Delete one session |
| `POST` | `/sessions/delete` | Body `{"ids": [...]}`; returns per-id results |

Mutating requests must send the header `X-Pen: 1`. Browsers can't attach custom headers from a
cross-site form or simple fetch without a CORS preflight (which the server never answers), so a
random web page cannot delete your sessions.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `COPILOT_HOME` | `~/.copilot` | Copilot data directory (same variable the CLI uses) |
| `PEN_SNAPSHOT` | `./sessions.json` | Agent snapshot file |

The port is the first positional argument (`python3 server.py 8765`).

## Refreshing the snapshot (`sessions.json`)

`sessions.json` is a list of `{id, agent, repository, branch, summary, created_at, source}`.
The CLI rows can be regenerated from the local store at any time; the cloud rows come from
Copilot's account history, which is easiest to pull from inside a Copilot CLI session — e.g.
ask Copilot to "refresh the agents dashboard snapshot" and it can query its session store and
rewrite the file.

## Privacy

`sessions.json` and `dashboard.html` contain your session titles, repository names and local
paths. They are listed in `.gitignore`; keep them out of public repos. If they were committed
before the ignore rule existed:

```bash
git rm --cached sessions.json dashboard.html
git commit -m "Stop tracking personal session data"
# to also scrub history: git filter-repo --invert-paths --path sessions.json --path dashboard.html
```

## Demo data

To try it without touching your real sessions, point `COPILOT_HOME` at a scratch directory that
contains `session-state/<uuid>/workspace.yaml` (+ an optional `events.jsonl`) and a
`session-store.db` with a `turns(session_id, turn_index)` table:

```bash
COPILOT_HOME=/tmp/demo PEN_SNAPSHOT=/tmp/demo/sessions.json python3 server.py 8799
```

Screenshots in `docs/` were produced this way with headless Chrome:

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
  --window-size=1400,820 --virtual-time-budget=4000 \
  --screenshot=docs/pen.png http://localhost:8799/
```

## Remote control from your phone

The creatures reflect what runs on *this* machine. Copilot CLI's `/remote on` lets you steer a
running session from GitHub web or mobile; the session still executes locally, so the CLI
creature will go to work when you prompt it from your phone.

## Files

```
server.py        HTTP server: static files, /state, /sessions, delete endpoints
index.html       creature pen + sessions manager (canvas + vanilla JS)
build.py         renders dashboard.html from sessions.json
sessions.json    agent snapshot (ignored by git)
dashboard.html   generated charts (ignored by git)
docs/            screenshots
```
