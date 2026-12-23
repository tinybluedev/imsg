# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Offline adapter tests against a fake imsg executable."""

from __future__ import annotations

import json
import logging
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from imsg_broker.adapter import open_adapter  # noqa: E402
from imsg_broker.errors import (  # noqa: E402
    AdapterDisabled,
    ChildTimeout,
    NoRegisteredIdentity,
    NotAllowlisted,
    SendUnknown,
)

FAKE = Path(__file__).resolve().parent / "fake_imsg.py"
PEER = "mailto:peer@example.com"
OTHER = "mailto:other@example.com"
SECRET_TEXT = "secret-body-should-not-leak"
SECRET_HANDLE = "mailto:secret-handle@example.com"


def write_identity(state: Path) -> None:
    state.mkdir(parents=True, exist_ok=True)
    for name in (
        "ids_cert.der",
        "ids_key.der",
        "ngm_identity.json",
        "push_identity.json",
    ):
        (state / name).write_bytes(b"fake")


class AdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.imsg_state = self.base / "imsg-state"
        self.adapter_state = self.base / "adapter-state"
        self.fake_dir = self.base / "fake"
        self.fake_dir.mkdir()
        write_identity(self.imsg_state)
        self.env = {
            "IMSG_ADAPTER_ENABLED": "1",
            "IMSG_ADAPTER_ALLOWLIST": PEER,
            "IMSG_ADAPTER_STATE_DIR": str(self.adapter_state),
            "IMSG_STATE_DIR": str(self.imsg_state),
            "IMSG_BIN": str(FAKE),
            "IMSG_ADAPTER_TIMEOUT_SECS": "5",
            "IMSG_ADAPTER_LISTEN_SECS": "1",
            "FAKE_IMSG_DIR": str(self.fake_dir),
        }
        self._old_env = {key: os.environ.get(key) for key in self.env}
        os.environ.update(self.env)

    def tearDown(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def adapter(self, **extra):
        env = dict(self.env)
        env.update(extra)
        os.environ.update(env)
        return open_adapter(env)

    def sends(self) -> list[dict]:
        path = self.fake_dir / "sends.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def argv_rows(self) -> list[dict]:
        path = self.fake_dir / "argv.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def queue_listen(self, rows: list[dict]) -> None:
        path = self.fake_dir / "listen.jsonl"
        with path.open("a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")

    def test_flag_off_starts_nothing(self) -> None:
        env = dict(self.env)
        env["IMSG_ADAPTER_ENABLED"] = "0"
        with mock.patch("imsg_broker.adapter.run_imsg") as run_mock, mock.patch(
            "pathlib.Path.is_file"
        ) as is_file:
            adapter = open_adapter(env)
            with self.assertRaises(AdapterDisabled):
                adapter.send("e1", PEER, SECRET_TEXT)
            with self.assertRaises(AdapterDisabled):
                adapter.poll()
            run_mock.assert_not_called()
            is_file.assert_not_called()
        self.assertFalse(self.adapter_state.exists())
        self.assertEqual(self.argv_rows(), [])

    def test_flag_malformed_starts_nothing(self) -> None:
        env = dict(self.env)
        env["IMSG_ADAPTER_ENABLED"] = "maybe"
        with mock.patch("imsg_broker.adapter.run_imsg") as run_mock:
            adapter = open_adapter(env)
            with self.assertRaises(AdapterDisabled):
                adapter.send("e1", PEER, SECRET_TEXT)
            run_mock.assert_not_called()
        self.assertEqual(self.argv_rows(), [])

    def test_empty_allowlist_allows_nothing(self) -> None:
        adapter = self.adapter(IMSG_ADAPTER_ALLOWLIST="")
        with self.assertRaises(NotAllowlisted):
            adapter.send("e1", PEER, SECRET_TEXT)
        self.assertEqual(self.sends(), [])

    def test_non_allowlisted_send_rejected(self) -> None:
        adapter = self.adapter()
        with self.assertRaises(NotAllowlisted):
            adapter.send("e1", OTHER, SECRET_TEXT)
        self.assertEqual(self.sends(), [])

    def test_non_allowlisted_incoming_dropped_without_recording_handle_or_content(self) -> None:
        adapter = self.adapter()
        self.queue_listen(
            [
                {
                    "kind": "msg",
                    "sender": SECRET_HANDLE,
                    "guid": "in-drop-1",
                    "text": SECRET_TEXT,
                }
            ]
        )
        handed = adapter.poll()
        self.assertEqual(handed, [])
        journal = (self.adapter_state / "journal.json").read_text(encoding="utf-8")
        self.assertNotIn(SECRET_HANDLE, journal)
        self.assertNotIn("secret-handle", journal)
        self.assertNotIn(SECRET_TEXT, journal)
        self.assertIn("in-drop-1", journal)

    def test_idempotent_send(self) -> None:
        adapter = self.adapter()
        first = adapter.send("evt-1", PEER, SECRET_TEXT)
        second = adapter.send("evt-1", PEER, SECRET_TEXT)
        self.assertEqual(first.state, "sent")
        self.assertEqual(second.state, "sent")
        self.assertEqual(len(self.sends()), 1)

    def test_idempotent_send_after_restart(self) -> None:
        adapter = self.adapter()
        adapter.send("evt-restart", PEER, SECRET_TEXT)
        adapter2 = self.adapter()
        again = adapter2.send("evt-restart", PEER, SECRET_TEXT)
        self.assertEqual(again.state, "sent")
        self.assertEqual(len(self.sends()), 1)

    def test_crash_in_flight_is_unknown_and_not_resent(self) -> None:
        def crash(point: str) -> None:
            if point == "after_in_flight":
                raise RuntimeError("simulated crash")

        env = dict(self.env)
        crashing = open_adapter(env, crash_hook=crash)
        with self.assertRaises(RuntimeError):
            crashing.send("evt-crash", PEER, SECRET_TEXT)
        self.assertEqual(self.sends(), [])
        recovered = open_adapter(env)
        with self.assertRaises(SendUnknown):
            recovered.send("evt-crash", PEER, SECRET_TEXT)
        self.assertEqual(recovered.status("evt-crash").state, "unknown")
        self.assertEqual(self.sends(), [])

    def test_crash_after_send_is_unknown_and_not_resent(self) -> None:
        def crash(point: str) -> None:
            if point == "after_send":
                raise RuntimeError("simulated crash after send")

        env = dict(self.env)
        crashing = open_adapter(env, crash_hook=crash)
        with self.assertRaises(RuntimeError):
            crashing.send("evt-crash-sent", PEER, SECRET_TEXT)
        self.assertEqual(len(self.sends()), 1)
        recovered = open_adapter(env)
        with self.assertRaises(SendUnknown):
            recovered.send("evt-crash-sent", PEER, SECRET_TEXT)
        self.assertEqual(recovered.status("evt-crash-sent").state, "unknown")
        self.assertEqual(len(self.sends()), 1)

    def test_repeated_incoming_handed_once(self) -> None:
        adapter = self.adapter()
        row = {
            "kind": "msg",
            "sender": PEER,
            "guid": "in-1",
            "text": "hello",
        }
        self.queue_listen([row])
        first = adapter.poll()
        self.queue_listen([row])
        second = adapter.poll()
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    def test_delivery_is_not_wake(self) -> None:
        adapter = self.adapter()
        sent = adapter.send("evt-deliv", PEER, SECRET_TEXT)
        self.queue_listen(
            [{"kind": "delivered", "guid": sent.guid, "sender": PEER}]
        )
        adapter.poll()
        status = adapter.status("evt-deliv")
        self.assertEqual(status.state, "delivered")
        self.assertNotEqual(status.state, "wake")

    def test_wake_requires_reply_with_matching_event_id(self) -> None:
        adapter = self.adapter()
        adapter.send("evt-wake", PEER, SECRET_TEXT)
        self.queue_listen(
            [
                {
                    "kind": "msg",
                    "sender": PEER,
                    "guid": "reply-wrong",
                    "text": "awake but no id",
                }
            ]
        )
        adapter.poll()
        self.assertEqual(adapter.status("evt-wake").state, "sent")
        self.queue_listen(
            [
                {
                    "kind": "msg",
                    "sender": PEER,
                    "guid": "reply-right",
                    "text": "ack [[imsg-event:evt-wake]]",
                }
            ]
        )
        handed = adapter.poll()
        self.assertEqual(handed[0].kind, "wake")
        self.assertEqual(adapter.status("evt-wake").state, "wake")

    def test_states_are_separate(self) -> None:
        adapter = self.adapter()
        sent = adapter.send("evt-states", PEER, SECRET_TEXT)
        self.assertEqual(adapter.status("evt-states").state, "sent")
        self.queue_listen([{"kind": "delivered", "guid": sent.guid, "sender": PEER}])
        adapter.poll()
        self.assertEqual(adapter.status("evt-states").state, "delivered")
        self.queue_listen(
            [
                {
                    "kind": "msg",
                    "sender": PEER,
                    "guid": "wake-states",
                    "text": "[[imsg-event:evt-states]]",
                }
            ]
        )
        adapter.poll()
        self.assertEqual(adapter.status("evt-states").state, "wake")

    def test_no_secrets_in_logs_metrics_errors_or_journal(self) -> None:
        adapter = self.adapter()
        log_stream = []

        class ListHandler(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                log_stream.append(self.format(record))

        logger = logging.getLogger("imsg_broker")
        handler = ListHandler()
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            adapter.send("evt-log", PEER, SECRET_TEXT)
            self.queue_listen(
                [
                    {
                        "kind": "msg",
                        "sender": SECRET_HANDLE,
                        "guid": "drop-log",
                        "text": SECRET_TEXT,
                    }
                ]
            )
            adapter.poll()
            with self.assertRaises(NotAllowlisted) as ctx:
                adapter.send("evt-log-2", SECRET_HANDLE, SECRET_TEXT)
        finally:
            logger.removeHandler(handler)
        blob = "\n".join(log_stream) + json.dumps(adapter.metrics()) + str(ctx.exception)
        journal = (self.adapter_state / "journal.json").read_text(encoding="utf-8")
        for secret in (SECRET_TEXT, SECRET_HANDLE, "secret-handle", PEER, "peer@example.com"):
            self.assertNotIn(secret, blob)
            self.assertNotIn(secret, journal)

    def test_timeout_on_child(self) -> None:
        adapter = self.adapter(IMSG_ADAPTER_TIMEOUT_SECS="0.2", FAKE_IMSG_SLEEP="2")
        with mock.patch.dict(os.environ, {"FAKE_IMSG_SLEEP": "2"}):
            with self.assertRaises(ChildTimeout):
                adapter.send("evt-timeout", PEER, SECRET_TEXT)

    def test_no_registered_identity(self) -> None:
        empty = self.base / "empty-state"
        empty.mkdir()
        with self.assertRaises(NoRegisteredIdentity) as ctx:
            self.adapter(IMSG_STATE_DIR=str(empty))
        self.assertIn("no registered identity", str(ctx.exception))

    def test_journal_permissions(self) -> None:
        adapter = self.adapter()
        adapter.send("evt-perm", PEER, SECRET_TEXT)
        mode = stat.S_IMODE((self.adapter_state / "journal.json").stat().st_mode)
        self.assertEqual(mode, 0o600)
        dir_mode = stat.S_IMODE(self.adapter_state.stat().st_mode)
        self.assertEqual(dir_mode, 0o700)

    def test_cli_text_not_on_adapter_argv(self) -> None:
        env = os.environ.copy()
        env.update(self.env)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "imsg_broker",
                "send",
                "--event-id",
                "evt-cli",
                "--handle",
                PEER,
            ],
            input=SECRET_TEXT,
            text=True,
            capture_output=True,
            env={**env, "PYTHONPATH": str(ROOT)},
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn(SECRET_TEXT, " ".join(proc.args if isinstance(proc.args, list) else []))
        self.assertNotIn(SECRET_TEXT, proc.stdout)
        self.assertNotIn(SECRET_TEXT, proc.stderr)

    def test_simulated_round_trip(self) -> None:
        """SIMULATED round trip against the fake imsg executable. Not a live send."""
        adapter = self.adapter()
        sent = adapter.send("evt-sim", PEER, "simulated-hello [[imsg-event:evt-sim]]")
        self.assertEqual(sent.state, "sent")
        self.queue_listen(
            [
                {"kind": "delivered", "guid": sent.guid, "sender": PEER},
                {
                    "kind": "msg",
                    "sender": PEER,
                    "guid": "sim-reply",
                    "text": "simulated-ack [[imsg-event:evt-sim]]",
                },
            ]
        )
        handed = adapter.poll()
        self.assertEqual(adapter.status("evt-sim").state, "wake")
        self.assertEqual(handed[0].kind, "wake")
        self.assertTrue(handed[0].text.startswith("simulated-ack"))


if __name__ == "__main__":
    unittest.main()
