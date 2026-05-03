"""
store.py — In-memory state store for the C2 server.

Holds beacon registrations, pending command queues, and result history.
All public methods are thread-safe via a single RLock so the store can
be safely shared across Flask request threads.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ─────────────────────────────────────────────────────────────────────────────
# Data structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Beacon:
    """Metadata for a registered beacon agent."""

    id: str
    hostname: str
    os: str
    ip: str
    registered_at: str
    last_seen: str


@dataclass
class Command:
    """A queued operator command waiting to be picked up by a beacon."""

    id: str
    beacon_id: str
    command: str
    queued_at: str


@dataclass
class Result:
    """A command result returned by a beacon."""

    command_id: str
    beacon_id: str
    command: str
    output: str
    exit_code: int
    received_at: str


# ─────────────────────────────────────────────────────────────────────────────
# Store
# ─────────────────────────────────────────────────────────────────────────────

class C2Store:
    """Thread-safe in-memory store for beacons, command queues, and results."""

    def __init__(self) -> None:
        self._lock:    threading.RLock         = threading.RLock()
        self._beacons: dict[str, Beacon]       = {}
        self._queues:  dict[str, list[Command]] = {}   # beacon_id → FIFO queue
        self._results: dict[str, list[Result]]  = {}   # beacon_id → history

    # ── Beacons ───────────────────────────────────────────────────────────

    def register(self, hostname: str, os_name: str, ip: str) -> Beacon:
        """Create and store a new beacon, returning the assigned object."""
        with self._lock:
            bid    = uuid.uuid4().hex[:8]
            now    = _now()
            beacon = Beacon(id=bid, hostname=hostname, os=os_name,
                            ip=ip, registered_at=now, last_seen=now)
            self._beacons[bid] = beacon
            self._queues[bid]  = []
            self._results[bid] = []
            return beacon

    def get_beacon(self, beacon_id: str) -> Optional[Beacon]:
        return self._beacons.get(beacon_id)

    def touch(self, beacon_id: str) -> None:
        """Update last_seen for a beacon — called on every check-in."""
        with self._lock:
            if beacon_id in self._beacons:
                self._beacons[beacon_id].last_seen = _now()

    def list_beacons(self) -> list[Beacon]:
        with self._lock:
            return list(self._beacons.values())

    # ── Commands ──────────────────────────────────────────────────────────

    def enqueue(self, beacon_id: str, command: str) -> Optional[Command]:
        """
        Add a command to the beacon's queue.

        Returns the new Command, or None if the beacon does not exist.
        """
        with self._lock:
            if beacon_id not in self._beacons:
                return None
            cmd = Command(
                id=uuid.uuid4().hex[:8],
                beacon_id=beacon_id,
                command=command,
                queued_at=_now(),
            )
            self._queues[beacon_id].append(cmd)
            return cmd

    def dequeue(self, beacon_id: str) -> Optional[Command]:
        """
        Pop and return the oldest pending command for a beacon.

        Returns None if the queue is empty or the beacon is unknown.
        """
        with self._lock:
            queue = self._queues.get(beacon_id, [])
            return queue.pop(0) if queue else None

    def pending_count(self, beacon_id: str) -> int:
        with self._lock:
            return len(self._queues.get(beacon_id, []))

    # ── Results ───────────────────────────────────────────────────────────

    def store_result(
        self,
        command_id: str,
        beacon_id: str,
        command: str,
        output: str,
        exit_code: int,
    ) -> Result:
        """Record a command result returned by a beacon."""
        with self._lock:
            result = Result(
                command_id=command_id,
                beacon_id=beacon_id,
                command=command,
                output=output,
                exit_code=exit_code,
                received_at=_now(),
            )
            if beacon_id not in self._results:
                self._results[beacon_id] = []
            self._results[beacon_id].append(result)
            return result

    def get_results(self, beacon_id: str) -> list[Result]:
        with self._lock:
            return list(self._results.get(beacon_id, []))

    # ── Test utility ──────────────────────────────────────────────────────

    def clear(self) -> None:
        """Reset all state.  Called only from the test suite."""
        with self._lock:
            self._beacons.clear()
            self._queues.clear()
            self._results.clear()
