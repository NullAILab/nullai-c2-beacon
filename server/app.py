"""
app.py — Flask C2 server.

Exposes two separate API surfaces:

  Beacon API  (/api/beacon/*)   — used by the beacon agent
  Operator API (/api/*)         — used by the operator dashboard / CLI

Authentication uses two independent shared-secret tokens set via environment
variables so the beacon and operator credentials are separate.

FOR EDUCATIONAL USE ONLY. See LICENSE for responsible use guidelines.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from functools import wraps

from flask import Flask, abort, jsonify, render_template, request

from store import C2Store

# ─────────────────────────────────────────────────────────────────────────────
# App setup
# ─────────────────────────────────────────────────────────────────────────────

app   = Flask(__name__)
store = C2Store()

OPERATOR_TOKEN = os.environ.get("OPERATOR_TOKEN", "changeme")
BEACON_TOKEN   = os.environ.get("BEACON_TOKEN",   "beaconkey")

_MAX_OUTPUT = 65_536  # cap beacon output at 64 KiB


# ─────────────────────────────────────────────────────────────────────────────
# Auth decorators
# ─────────────────────────────────────────────────────────────────────────────

def _require(header: str, expected: str):
    """Decorator factory: abort 401 if the named header does not match."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if request.headers.get(header) != expected:
                abort(401)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


require_operator = _require("X-Operator-Token", OPERATOR_TOKEN)
require_beacon   = _require("X-Beacon-Token",   BEACON_TOKEN)


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/")
def dashboard():
    return render_template("dashboard.html")


# ─────────────────────────────────────────────────────────────────────────────
# Beacon API  (authenticated with BEACON_TOKEN)
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/api/beacon/register", methods=["POST"])
@require_beacon
def beacon_register():
    """
    Register a new beacon agent.

    Request body (JSON):
        hostname  str   — machine hostname
        os        str   — operating system name

    Response 201:
        id  str   — assigned beacon ID
    """
    data    = request.get_json(silent=True) or {}
    beacon  = store.register(
        hostname=data.get("hostname", "unknown"),
        os_name =data.get("os",       "unknown"),
        ip      =request.remote_addr or "unknown",
    )
    return jsonify({"id": beacon.id}), 201


@app.route("/api/beacon/<bid>/poll", methods=["GET"])
@require_beacon
def beacon_poll(bid: str):
    """
    Check in and retrieve the next pending command.

    Response 200:
        command_id  str | null
        command     str | null
    """
    beacon = store.get_beacon(bid)
    if not beacon:
        abort(404)
    store.touch(bid)
    cmd = store.dequeue(bid)
    if cmd:
        return jsonify({"command_id": cmd.id, "command": cmd.command})
    return jsonify({"command_id": None, "command": None})


@app.route("/api/beacon/<bid>/result", methods=["POST"])
@require_beacon
def beacon_result(bid: str):
    """
    Submit a command result.

    Request body (JSON):
        command_id  str   — ID returned by the poll endpoint
        command     str   — the command that was executed
        output      str   — combined stdout + stderr (truncated to 64 KiB)
        exit_code   int   — process exit code
    """
    if not store.get_beacon(bid):
        abort(404)
    data = request.get_json(silent=True) or {}
    store.store_result(
        command_id=data.get("command_id", ""),
        beacon_id =bid,
        command   =data.get("command",    ""),
        output    =data.get("output",     "")[:_MAX_OUTPUT],
        exit_code =int(data.get("exit_code", 0)),
    )
    return jsonify({"received": True}), 201


# ─────────────────────────────────────────────────────────────────────────────
# Operator API  (authenticated with OPERATOR_TOKEN)
# ─────────────────────────────────────────────────────────────────────────────

@app.route("/api/beacons", methods=["GET"])
@require_operator
def list_beacons():
    """List all registered beacons."""
    beacons = [asdict(b) for b in store.list_beacons()]
    # Annotate with pending command count
    for b in beacons:
        b["pending"] = store.pending_count(b["id"])
    return jsonify(beacons)


@app.route("/api/command", methods=["POST"])
@require_operator
def queue_command():
    """
    Queue a command for a beacon.

    Request body (JSON):
        beacon_id  str   — target beacon ID
        command    str   — shell command to run
    """
    data      = request.get_json(silent=True) or {}
    beacon_id = data.get("beacon_id", "").strip()
    command   = data.get("command",   "").strip()

    if not beacon_id or not command:
        abort(400)

    cmd = store.enqueue(beacon_id, command)
    if cmd is None:
        abort(404)

    return jsonify(asdict(cmd)), 201


@app.route("/api/results/<bid>", methods=["GET"])
@require_operator
def get_results(bid: str):
    """Return the command result history for a beacon."""
    if not store.get_beacon(bid):
        abort(404)
    return jsonify([asdict(r) for r in store.get_results(bid)])


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", 5000))
    app.run(host=host, port=port, debug=False)
