# Architecture Notes — Simple C2 Beacon

## Authentication model

Two independent shared-secret tokens are used:

- **BEACON_TOKEN** — sent by the beacon agent in `X-Beacon-Token` header.
  Known only to the operator who deploys beacons.
- **OPERATOR_TOKEN** — sent by the dashboard/CLI in `X-Operator-Token` header.
  Known only to the human operator.

This separation means a compromised beacon cannot enumerate other beacons
or read results — it can only register, poll for its own commands, and submit
results.  In a production C2, per-beacon asymmetric keys would be used instead.

## Command queue design

Each beacon has its own FIFO queue (`deque` semantics implemented via `list.pop(0)`).
The queue is drained one command at a time — the beacon must submit a result
before it can pull the next command.  This is intentional: it keeps the state
machine simple and avoids the beacon accumulating a backlog of commands that it
might not be able to execute.

A production C2 (e.g. Cobalt Strike) typically sends one task at a time anyway,
but may pipeline multiple tasks with a "sleep 0" trick to get immediate response.

## Why HTTP polling instead of WebSockets

HTTP polling is the most common real-world C2 transport because:
1. It blends with normal web traffic (GET requests look like browser activity)
2. It works through most corporate firewalls (outbound HTTP/HTTPS allowed)
3. It is stateless — the server does not need to track open connections

The trade-off is latency: commands are only delivered on the next check-in.
With a 30-second interval, operator → beacon round-trip is up to 30 seconds.

WebSockets would give near-instant delivery but are more detectable because
they maintain a persistent connection — anomaly detection looks for long-lived
connections to unusual hosts.

## Jitter

`sleep(interval + random.randint(-jitter, jitter))` randomises the polling
period.  Without jitter, a beacon with a 30-second interval produces a
statistically precise signal: network flow logs show an outbound HTTP GET every
30.0 ± 0.1 seconds.  Statistical timing analysis identifies this trivially.

With ±5 seconds of jitter the inter-arrival time follows a uniform distribution
U(25, 35), which is much harder to distinguish from legitimate periodic traffic
(health checks, metrics agents, etc.).

## Thread safety in C2Store

The store uses a single `threading.RLock` (reentrant) rather than per-collection
locks.  The RLock allows a thread that already holds the lock to re-acquire it —
useful if internal methods need to call each other.  Because Flask runs each
request in its own thread, the lock prevents two concurrent requests from
corrupting the queue ordering.

## Detection

The beacon is deliberately easy to detect.  This is educational — the goal is
to show defenders what to look for:

1. `python-urllib` in the User-Agent string
2. Regular GET requests to `/api/beacon/<id>/poll`
3. `Content-Type: application/json` POSTs after each command
4. Process tree: Python spawning `cmd.exe` / `sh` children

A real C2 agent would: custom User-Agent, random URL paths, HTTPS domain fronting,
encrypted payload, process injection to avoid Python parent.

## Extending to HTTPS

Pass `ssl_context='adhoc'` (requires pyOpenSSL) or a proper cert tuple to
`app.run()` for TLS termination.  Better: put nginx in front as a reverse proxy
and terminate TLS there, which also lets you add rate limiting and access control
without touching application code.
