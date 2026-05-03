"""
test_server.py — Integration tests for the Flask C2 server routes.

Uses Flask's built-in test client.  Each test gets a clean store via the
autouse fixture so tests are fully independent.
"""

import json
import pytest

import app as app_module
from app import app
from store import C2Store

OPERATOR = {"X-Operator-Token": "changeme"}
BEACON   = {"X-Beacon-Token":   "beaconkey"}


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def reset_store():
    """Replace the store with a fresh instance before each test."""
    fresh = C2Store()
    app_module.store = fresh
    yield fresh
    fresh.clear()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def do_register(client, hostname="host1"):
    return client.post(
        "/api/beacon/register",
        data=json.dumps({"hostname": hostname, "os": "Linux"}),
        content_type="application/json",
        headers=BEACON,
    )


def register_id(client, hostname="host1") -> str:
    return do_register(client, hostname).get_json()["id"]


def queue_cmd(client, bid, command):
    return client.post(
        "/api/command",
        data=json.dumps({"beacon_id": bid, "command": command}),
        content_type="application/json",
        headers=OPERATOR,
    )


def submit_result(client, bid, cmd_id, output="out", exit_code=0, command="cmd"):
    return client.post(
        f"/api/beacon/{bid}/result",
        data=json.dumps({
            "command_id": cmd_id,
            "command":    command,
            "output":     output,
            "exit_code":  exit_code,
        }),
        content_type="application/json",
        headers=BEACON,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboard:
    def test_root_returns_html(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        assert b"Operator Console" in resp.data


# ─────────────────────────────────────────────────────────────────────────────
# Beacon registration
# ─────────────────────────────────────────────────────────────────────────────

class TestBeaconRegister:
    def test_register_returns_201(self, client):
        assert do_register(client).status_code == 201

    def test_register_returns_id(self, client):
        data = do_register(client).get_json()
        assert "id" in data and isinstance(data["id"], str)

    def test_register_without_token_returns_401(self, client):
        resp = client.post(
            "/api/beacon/register",
            data=json.dumps({"hostname": "h"}),
            content_type="application/json",
        )
        assert resp.status_code == 401

    def test_register_wrong_token_returns_401(self, client):
        resp = client.post(
            "/api/beacon/register",
            data=json.dumps({"hostname": "h"}),
            content_type="application/json",
            headers={"X-Beacon-Token": "wrong"},
        )
        assert resp.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Beacon poll
# ─────────────────────────────────────────────────────────────────────────────

class TestBeaconPoll:
    def test_poll_empty_queue(self, client):
        bid  = register_id(client)
        resp = client.get(f"/api/beacon/{bid}/poll", headers=BEACON)
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["command"] is None
        assert data["command_id"] is None

    def test_poll_unknown_beacon_returns_404(self, client):
        resp = client.get("/api/beacon/unknown123/poll", headers=BEACON)
        assert resp.status_code == 404

    def test_poll_returns_queued_command(self, client):
        bid = register_id(client)
        queue_cmd(client, bid, "whoami")
        resp = client.get(f"/api/beacon/{bid}/poll", headers=BEACON)
        data = resp.get_json()
        assert data["command"] == "whoami"
        assert data["command_id"] is not None

    def test_poll_dequeues_command_so_second_poll_is_empty(self, client):
        bid = register_id(client)
        queue_cmd(client, bid, "id")
        client.get(f"/api/beacon/{bid}/poll", headers=BEACON)   # consume
        resp = client.get(f"/api/beacon/{bid}/poll", headers=BEACON)
        assert resp.get_json()["command"] is None

    def test_poll_without_token_returns_401(self, client):
        bid = register_id(client)
        assert client.get(f"/api/beacon/{bid}/poll").status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Submit result
# ─────────────────────────────────────────────────────────────────────────────

class TestBeaconResult:
    def test_submit_result_returns_201(self, client):
        bid  = register_id(client)
        resp = submit_result(client, bid, "cmd1")
        assert resp.status_code == 201

    def test_submit_result_unknown_beacon_returns_404(self, client):
        resp = submit_result(client, "bad", "cmd1")
        assert resp.status_code == 404

    def test_submit_result_without_token_returns_401(self, client):
        bid  = register_id(client)
        resp = client.post(f"/api/beacon/{bid}/result",
                           data=json.dumps({}), content_type="application/json")
        assert resp.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Operator: list beacons
# ─────────────────────────────────────────────────────────────────────────────

class TestListBeacons:
    def test_list_empty(self, client):
        resp = client.get("/api/beacons", headers=OPERATOR)
        assert resp.status_code == 200
        assert resp.get_json() == []

    def test_list_shows_registered_beacons(self, client):
        register_id(client, "host-a")
        register_id(client, "host-b")
        beacons = client.get("/api/beacons", headers=OPERATOR).get_json()
        assert len(beacons) == 2

    def test_list_includes_pending_count(self, client):
        bid = register_id(client)
        queue_cmd(client, bid, "ls")
        beacons = client.get("/api/beacons", headers=OPERATOR).get_json()
        assert beacons[0]["pending"] == 1

    def test_list_without_operator_token_returns_401(self, client):
        assert client.get("/api/beacons").status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Operator: queue command
# ─────────────────────────────────────────────────────────────────────────────

class TestQueueCommand:
    def test_queue_returns_201(self, client):
        bid  = register_id(client)
        resp = queue_cmd(client, bid, "ls")
        assert resp.status_code == 201

    def test_queue_returns_command_object(self, client):
        bid  = register_id(client)
        data = queue_cmd(client, bid, "ls -la").get_json()
        assert data["command"] == "ls -la"
        assert "id" in data and "queued_at" in data

    def test_queue_unknown_beacon_returns_404(self, client):
        resp = queue_cmd(client, "nonexistent", "ls")
        assert resp.status_code == 404

    def test_queue_empty_command_returns_400(self, client):
        bid  = register_id(client)
        resp = client.post(
            "/api/command",
            data=json.dumps({"beacon_id": bid, "command": ""}),
            content_type="application/json",
            headers=OPERATOR,
        )
        assert resp.status_code == 400

    def test_queue_without_operator_token_returns_401(self, client):
        resp = client.post(
            "/api/command",
            data=json.dumps({"beacon_id": "x", "command": "ls"}),
            content_type="application/json",
        )
        assert resp.status_code == 401

    def test_queue_fifo_order_preserved(self, client):
        bid = register_id(client)
        for cmd in ["cmd1", "cmd2", "cmd3"]:
            queue_cmd(client, bid, cmd)
        for expected in ["cmd1", "cmd2", "cmd3"]:
            data = client.get(f"/api/beacon/{bid}/poll", headers=BEACON).get_json()
            assert data["command"] == expected


# ─────────────────────────────────────────────────────────────────────────────
# Operator: get results
# ─────────────────────────────────────────────────────────────────────────────

class TestGetResults:
    def test_results_empty(self, client):
        bid  = register_id(client)
        resp = client.get(f"/api/results/{bid}", headers=OPERATOR)
        assert resp.status_code == 200
        assert resp.get_json() == []

    def test_results_returned_after_submit(self, client):
        bid = register_id(client)
        submit_result(client, bid, "c1", output="root", exit_code=0)
        results = client.get(f"/api/results/{bid}", headers=OPERATOR).get_json()
        assert len(results) == 1
        assert results[0]["output"] == "root"

    def test_results_unknown_beacon_returns_404(self, client):
        resp = client.get("/api/results/nonexistent", headers=OPERATOR)
        assert resp.status_code == 404

    def test_results_without_operator_token_returns_401(self, client):
        bid = register_id(client)
        assert client.get(f"/api/results/{bid}").status_code == 401

    def test_results_accumulate(self, client):
        bid = register_id(client)
        for i in range(5):
            submit_result(client, bid, f"c{i}", output=f"out{i}")
        results = client.get(f"/api/results/{bid}", headers=OPERATOR).get_json()
        assert len(results) == 5
