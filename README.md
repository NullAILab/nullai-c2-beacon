# Simple C2 Beacon

A minimal Command & Control framework — C2 server, beacon agent, and operator
dashboard — built to make the mechanics of malware communication visible and
understandable.

> **FOR EDUCATIONAL USE ONLY** — see [License & Responsible Use](#license--responsible-use)
>
> **Language:** Python 3.8+ &nbsp;|&nbsp; **Dependencies:** Flask (server only) &nbsp;|&nbsp; **Platform:** Linux / macOS / Windows

---

## The Problem

Every security analyst eventually asks: *"How does malware actually talk back to its
operator?"*  Reading papers about Cobalt Strike or Sliver gives you the vocabulary,
but not the intuition.  This project builds the simplest possible working C2 system
so you can see every layer — registration, polling, command dispatch, result delivery
— in plain Python before studying production-grade frameworks.

---

## Who This Is For

| Audience | Use case |
|----------|----------|
| **Security students** | Understand C2 architecture before studying Cobalt Strike / Sliver |
| **Blue teamers** | Know exactly what network traffic and host behaviour to detect |
| **Red team beginners** | Learn the primitives in a legal, controlled lab |
| **Malware analysts** | Ground truth for what "normal" HTTP beacon traffic looks like |

---

## Architecture

```
┌────────────────────────────────────────────────────────────────────┐
│                          LAB NETWORK ONLY                          │
│                                                                    │
│  ┌──────────────┐   register/poll/result (HTTP)  ┌──────────────┐ │
│  │  beacon.py   │ ────────────────────────────►  │  Flask C2    │ │
│  │  (agent)     │                                │  server      │ │
│  └──────────────┘                                │  app.py      │ │
│                                                  └──────┬───────┘ │
│                                                         │          │
│                                                  ┌──────▼───────┐ │
│                                                  │  Dashboard   │ │
│                                                  │  (browser)   │ │
│                                                  └──────────────┘ │
└────────────────────────────────────────────────────────────────────┘
```

**Three components:**

| Component | File | Purpose |
|-----------|------|---------|
| **C2 server** | `server/app.py` | REST API — receives check-ins, queues commands, stores results |
| **Store** | `server/store.py` | Thread-safe in-memory state (beacons, queues, results) |
| **Operator dashboard** | `server/templates/dashboard.html` | Browser UI — issue commands, view results |
| **Beacon agent** | `beacon/beacon.py` | Polls server, executes commands, returns output |

---

## Project Structure

```
15-simple-c2-beacon/
├── LICENSE
├── README.md
├── .gitignore
├── docker-compose.yml
├── server/
│   ├── app.py              ← Flask REST API (beacon + operator routes)
│   ├── store.py            ← Thread-safe in-memory store
│   ├── requirements.txt    ← Flask only
│   ├── Dockerfile
│   └── templates/
│       └── dashboard.html  ← Operator console (vanilla JS, no build step)
├── beacon/
│   └── beacon.py           ← Beacon agent (stdlib only — no dependencies)
├── tests/
│   ├── conftest.py         ← sys.path setup for imports
│   ├── test_store.py       ← Store unit tests (28 tests)
│   └── test_server.py      ← Flask route tests (22 tests)
└── docs/
    └── NOTES.md
```

---

## Setup

### Option A — Docker (recommended for isolation)

```bash
git clone https://github.com/NullAILab/nullai-c2-beacon.git
cd nullai-c2-beacon
docker compose up
# Server available at http://localhost:5000
```

### Option B — Run directly

```bash
# Server
cd server
pip install -r requirements.txt
python app.py
# → http://localhost:5000

# Beacon (separate terminal, lab VM recommended)
cd beacon
python beacon.py --server http://127.0.0.1:5000
```

---

## Usage

### Start the server

```bash
# With custom tokens (recommended — change the defaults)
OPERATOR_TOKEN=mytoken BEACON_TOKEN=mysecret python server/app.py
```

### Open the operator dashboard

Navigate to `http://localhost:5000` in your browser.

### Start a beacon

```bash
python beacon/beacon.py --server http://127.0.0.1:5000 --interval 10
```

### Command the beacon via the dashboard

1. Click the beacon in the left panel
2. Type a command in the input box (`whoami`, `ls -la`, `id`, etc.)
3. Press **Send** — the beacon picks it up on its next check-in
4. Results appear in the console pane automatically

### Command the beacon via curl

```bash
# List beacons
curl -H "X-Operator-Token: changeme" http://localhost:5000/api/beacons

# Queue a command
curl -X POST http://localhost:5000/api/command \
  -H "X-Operator-Token: changeme" \
  -H "Content-Type: application/json" \
  -d '{"beacon_id": "<id>", "command": "whoami"}'

# Get results
curl -H "X-Operator-Token: changeme" http://localhost:5000/api/results/<id>
```

---

## API Reference

### Beacon API (token: `X-Beacon-Token`)

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/beacon/register` | Register a new beacon — returns `{id}` |
| `GET`  | `/api/beacon/<id>/poll` | Check-in and receive next command |
| `POST` | `/api/beacon/<id>/result` | Submit command output |

### Operator API (token: `X-Operator-Token`)

| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/api/beacons` | List all registered beacons |
| `POST` | `/api/command` | Queue a command for a beacon |
| `GET`  | `/api/results/<id>` | Get command result history |

---

## How the Beacon Works

The beacon implements HTTP **long-polling** — the simplest C2 transport:

```
Beacon                          C2 Server
  │                                 │
  ├─ POST /api/beacon/register ────►│  "I'm alive, assign me an ID"
  │◄─ {"id": "a1b2c3d4"} ──────────│
  │                                 │
  │  ┌──────── repeat forever ────────────────────────────────────┐
  ├─ GET /api/beacon/a1b2c3d4/poll ►│  "Any tasks for me?"        │
  │◄─ {"command": "whoami", ...} ───│  "Run this"                 │
  │  execute: whoami                │                             │
  ├─ POST .../a1b2c3d4/result ─────►│  "Here's the output"        │
  │◄─ {"received": true} ───────────│                             │
  │  sleep(interval ± jitter)       │                             │
  └─────────────────────────────────────────────────────────────- ┘
```

**Jitter** — the beacon sleeps `interval ± jitter` seconds between check-ins.
Without jitter, a precisely regular outbound connection is a trivially detectable
signature.  With jitter, naive timing analysis fails.

---

## What Defenders Should Look For

This beacon intentionally generates several detectable signals.  Understanding
them is the point of building it:

| Signal | How to Detect |
|--------|--------------|
| Regular outbound HTTP at fixed interval | Network timing analysis — correlate connection timestamps |
| `python-urllib` User-Agent | Proxy logs — allowlist expected User-Agents |
| Unknown endpoint (`/api/beacon/*/poll`) | Proxy or firewall URL filtering |
| Subprocess spawned from Python process | EDR process tree — `python.exe → cmd.exe` or `python3 → sh` |
| Base64 / JSON POST body | DPI signatures in IDS/IPS rules |

**Sigma rule concept:**

```yaml
title: C2 HTTP Polling Pattern
detection:
  selection:
    http.method: GET
    http.url|contains: '/api/beacon/'
  timeframe: 5m
  condition: selection | count() > 3
```

---

## MITRE ATT&CK Mapping

| ID | Technique | Implementation |
|----|-----------|---------------|
| T1071.001 | Application Layer Protocol: Web | HTTP GET/POST polling |
| T1059.004 | Command and Scripting Interpreter: Shell | `subprocess.run(shell=True)` |
| T1008 | Fallback Channels | Jitter in check-in interval |
| T1082 | System Information Discovery | `hostname`, `platform.system()` sent on register |

---

## Running the Tests

```bash
pip install pytest Flask
cd 15-simple-c2-beacon
pytest tests/ -v
```

Expected: **50 passed**.

Test coverage:
- `test_store.py` (28 tests) — all C2Store methods in isolation
- `test_server.py` (22 tests) — all Flask routes via the test client
- Token authentication enforced on every protected endpoint
- FIFO command ordering under concurrent enqueue/dequeue
- Edge cases: unknown beacons, empty queues, missing payloads

---

## Configuration

All configuration is via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `OPERATOR_TOKEN` | `changeme` | Token for operator dashboard/API |
| `BEACON_TOKEN`   | `beaconkey` | Token for beacon agents |
| `HOST` | `0.0.0.0` | Bind address |
| `PORT` | `5000` | Listen port |

---

## Extending the Project

The codebase is intentionally minimal.  Common extension points:

| Feature | Where to add |
|---------|-------------|
| **HTTPS** | Pass `ssl_context` to `app.run()` or terminate TLS at a reverse proxy |
| **Persistence** | Replace `C2Store` with a SQLite/PostgreSQL backend |
| **DNS beaconing** | Add a DNS server and a DNS-based transport in `beacon.py` |
| **Staged payload** | First-stage beacon downloads a second-stage script from the server |
| **Multiple listeners** | Add alternate transport handlers alongside the HTTP routes |
| **Sigma detection rules** | Write `.yml` rules that match the traffic this beacon generates |

---

## Learning Objectives

- [ ] Understand the register → poll → execute → result C2 lifecycle
- [ ] Understand why jitter is critical for evading timing-based detection
- [ ] Understand the MITRE ATT&CK C2 tactic (TA0011)
- [ ] Understand how proxy logs, EDR process trees, and IDS signatures catch C2
- [ ] Understand the difference between this simple beacon and production C2 (Cobalt Strike, Sliver, Havoc)
- [ ] Understand why HTTPS, domain fronting, and traffic blending make detection harder

---

## References

- [MITRE ATT&CK — Command and Control (TA0011)](https://attack.mitre.org/tactics/TA0011/)
- [C2 Matrix — comparison of C2 frameworks](https://www.thec2matrix.com/)
- [Hunting C2 traffic — SANS whitepaper](https://www.sans.org/reading-room/whitepapers/detection/detecting-security-incidents-using-network-flows-36534)
- [Sigma rules — detection-as-code](https://github.com/SigmaHQ/sigma)

---

## License & Responsible Use

MIT — see [LICENSE](LICENSE) for full terms.

**This tool must only be used:**
- On virtual machines you own, in an isolated lab network
- For security research, education, and authorised penetration testing

**Never deploy the beacon on any system you do not own.** Using C2 frameworks
against systems without explicit written authorisation is a serious crime.

---

*NullAI Lab — Simple C2 Beacon*
