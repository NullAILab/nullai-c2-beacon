"""
test_store.py — Unit tests for the C2Store data layer.

All tests use C2Store directly without Flask — pure unit tests.
"""

import pytest
from store import C2Store


@pytest.fixture
def store():
    s = C2Store()
    yield s
    s.clear()


# ─────────────────────────────────────────────────────────────────────────────
# Registration
# ─────────────────────────────────────────────────────────────────────────────

class TestRegistration:
    def test_register_returns_beacon_with_id(self, store):
        b = store.register("host1", "Linux", "10.0.0.1")
        assert b.id and isinstance(b.id, str)

    def test_register_stores_hostname(self, store):
        b = store.register("my-machine", "Windows", "1.2.3.4")
        assert store.get_beacon(b.id).hostname == "my-machine"

    def test_register_assigns_unique_ids(self, store):
        ids = {store.register(f"h{i}", "Linux", "1.1.1.1").id for i in range(10)}
        assert len(ids) == 10

    def test_get_beacon_unknown_id_returns_none(self, store):
        assert store.get_beacon("nonexistent") is None

    def test_list_beacons_empty(self, store):
        assert store.list_beacons() == []

    def test_list_beacons_returns_all(self, store):
        for i in range(3):
            store.register(f"h{i}", "Linux", "1.1.1.1")
        assert len(store.list_beacons()) == 3


# ─────────────────────────────────────────────────────────────────────────────
# Touch (last_seen update)
# ─────────────────────────────────────────────────────────────────────────────

class TestTouch:
    def test_touch_updates_last_seen(self, store):
        b  = store.register("h", "Linux", "1.1.1.1")
        ts = store.get_beacon(b.id).last_seen
        import time; time.sleep(0.01)  # ensure clock moves
        store.touch(b.id)
        assert store.get_beacon(b.id).last_seen >= ts

    def test_touch_unknown_beacon_does_not_raise(self, store):
        store.touch("nonexistent")  # must not raise


# ─────────────────────────────────────────────────────────────────────────────
# Command queue
# ─────────────────────────────────────────────────────────────────────────────

class TestCommandQueue:
    def test_enqueue_returns_command(self, store):
        b   = store.register("h", "Linux", "1.1.1.1")
        cmd = store.enqueue(b.id, "whoami")
        assert cmd is not None
        assert cmd.command == "whoami"
        assert cmd.beacon_id == b.id

    def test_enqueue_unknown_beacon_returns_none(self, store):
        assert store.enqueue("bad", "ls") is None

    def test_dequeue_returns_command(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        store.enqueue(b.id, "id")
        cmd = store.dequeue(b.id)
        assert cmd is not None
        assert cmd.command == "id"

    def test_dequeue_empty_queue_returns_none(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        assert store.dequeue(b.id) is None

    def test_dequeue_is_fifo(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        for c in ["cmd1", "cmd2", "cmd3"]:
            store.enqueue(b.id, c)
        results = [store.dequeue(b.id).command for _ in range(3)]
        assert results == ["cmd1", "cmd2", "cmd3"]

    def test_dequeue_removes_command_from_queue(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        store.enqueue(b.id, "ls")
        store.dequeue(b.id)
        assert store.dequeue(b.id) is None

    def test_pending_count_tracks_queue_length(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        assert store.pending_count(b.id) == 0
        store.enqueue(b.id, "ls")
        assert store.pending_count(b.id) == 1
        store.enqueue(b.id, "id")
        assert store.pending_count(b.id) == 2
        store.dequeue(b.id)
        assert store.pending_count(b.id) == 1


# ─────────────────────────────────────────────────────────────────────────────
# Results
# ─────────────────────────────────────────────────────────────────────────────

class TestResults:
    def test_store_result_persists(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        store.store_result("cmd1", b.id, "whoami", "root", 0)
        results = store.get_results(b.id)
        assert len(results) == 1
        assert results[0].output == "root"

    def test_get_results_empty(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        assert store.get_results(b.id) == []

    def test_get_results_unknown_beacon(self, store):
        assert store.get_results("nonexistent") == []

    def test_multiple_results_all_returned(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        for i in range(5):
            store.store_result(f"c{i}", b.id, f"cmd{i}", f"out{i}", 0)
        assert len(store.get_results(b.id)) == 5

    def test_result_exit_code_stored(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        store.store_result("c1", b.id, "false", "", 1)
        assert store.get_results(b.id)[0].exit_code == 1


# ─────────────────────────────────────────────────────────────────────────────
# Clear
# ─────────────────────────────────────────────────────────────────────────────

class TestClear:
    def test_clear_removes_all_beacons(self, store):
        store.register("h", "Linux", "1.1.1.1")
        store.clear()
        assert store.list_beacons() == []

    def test_clear_allows_fresh_start(self, store):
        b = store.register("h", "Linux", "1.1.1.1")
        store.enqueue(b.id, "ls")
        store.clear()
        # After clear, the old beacon ID no longer exists
        assert store.get_beacon(b.id) is None
