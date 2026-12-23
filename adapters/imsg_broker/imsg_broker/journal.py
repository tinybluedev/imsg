# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Durable event journal. Stores event IDs, states, and message GUIDs only."""

from __future__ import annotations

import fcntl
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _thread_lock_for(path: str) -> threading.Lock:
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(path)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[path] = lock
        return lock

SEND_STATES = frozenset(
    {"accepted", "in_flight", "sent", "delivered", "wake", "unknown"}
)


class Journal:
    def __init__(self, state_dir: str) -> None:
        self.dir = Path(state_dir)
        self.path = self.dir / "journal.json"
        self.lock_path = self.dir / "journal.lock"
        self._ensure_dir()
        self.data: dict[str, Any] = {"sends": {}, "incoming": {}}

    def _ensure_dir(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"sends": {}, "incoming": {}}
        with self.path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        data.setdefault("sends", {})
        data.setdefault("incoming", {})
        return data

    def recover_stale(self) -> None:
        """Caller must hold the exclusive lock. Stale in-flight sends become unknown."""
        changed = False
        for rec in self.data["sends"].values():
            if rec.get("state") in {"accepted", "in_flight"}:
                rec["state"] = "unknown"
                changed = True
        if changed:
            self.save()

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        # flock is per-process on Linux, so a thread lock covers two adapter
        # instances in one process. flock covers separate processes.
        thread_lock = _thread_lock_for(str(self.lock_path.resolve()))
        thread_lock.acquire()
        try:
            fd = os.open(str(self.lock_path), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                self.data = self._load()
                self.recover_stale()
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
        finally:
            thread_lock.release()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        payload = json.dumps(self.data, separators=(",", ":"), sort_keys=True)
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, payload.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, self.path)
        os.chmod(self.path, 0o600)

    def get_send(self, event_id: str) -> dict[str, Any] | None:
        rec = self.data["sends"].get(event_id)
        return dict(rec) if rec else None

    def put_send(self, event_id: str, state: str, guid: str | None = None) -> None:
        if state not in SEND_STATES:
            raise ValueError("invalid send state")
        rec = self.data["sends"].get(event_id, {})
        rec["state"] = state
        if guid:
            rec["guid"] = guid
        self.data["sends"][event_id] = rec
        self.save()

    def find_send_by_guid(self, guid: str) -> str | None:
        for event_id, rec in self.data["sends"].items():
            if rec.get("guid") == guid:
                return event_id
        return None

    def incoming_seen(self, incoming_id: str) -> bool:
        return incoming_id in self.data["incoming"]

    def mark_incoming(self, incoming_id: str, kind: str) -> None:
        self.data["incoming"][incoming_id] = {"kind": kind}
        self.save()
