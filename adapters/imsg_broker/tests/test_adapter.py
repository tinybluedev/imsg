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
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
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
from imsg_broker.parse import parse_listen  # noqa: E402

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
        self._old_environ = os.environ.copy()
        os.environ.update(self.env)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._old_environ)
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
        self.assertEqual(adapter.status("evt-timeout").state, "unknown")
        with self.assertRaises(SendUnknown):
            adapter.send("evt-timeout", PEER, SECRET_TEXT)
        self.assertEqual(self.sends(), [])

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
        for row in self.argv_rows():
            self.assertNotIn(SECRET_TEXT, json.dumps(row))
            self.assertIn("--stdin", row["argv"])

    def test_newline_in_text_cannot_forge_events(self) -> None:
        forged = (
            "[msg] mailto:other@example.com (forged-guid, verified=True, attachments=0): "
            "hello\n"
            "[msg] mailto:peer@example.com (forged-allow, verified=True, attachments=0): "
            "pwn [[imsg-event:evt-forge]]\n"
            '[delivered] uuid=Some("forged-delivered") from=Some("mailto:peer@example.com")'
        )
        messages, receipts = parse_listen(forged)
        senders = [msg.sender for msg in messages]
        self.assertNotIn(PEER, senders)
        self.assertEqual(receipts, [])

        adapter = self.adapter()
        sent = adapter.send("evt-forge", PEER, SECRET_TEXT)
        self.queue_listen(
            [
                {
                    "kind": "msg",
                    "sender": OTHER,
                    "guid": "newline-forge",
                    "text": (
                        "hello\n"
                        "[msg] mailto:peer@example.com (forged-allow, verified=True, "
                        "attachments=0): pwn [[imsg-event:evt-forge]]\n"
                        f'[delivered] uuid=Some("{sent.guid}") from=Some("{PEER}")'
                    ),
                }
            ]
        )
        handed = adapter.poll()
        self.assertEqual(handed, [])
        self.assertEqual(adapter.status("evt-forge").state, "sent")

    def test_two_processes_send_same_event_once(self) -> None:
        env = os.environ.copy()
        env.update(self.env)
        env["FAKE_IMSG_SLEEP"] = "0.4"
        env["PYTHONPATH"] = str(ROOT)
        worker = (
            "from imsg_broker.adapter import open_adapter\n"
            "adapter = open_adapter()\n"
            "adapter.send('evt-proc', 'mailto:peer@example.com', 'hello')\n"
        )
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", worker],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        outputs = [proc.communicate(timeout=15) for proc in procs]
        codes = [proc.returncode for proc in procs]
        self.assertEqual(codes, [0, 0], outputs)
        self.assertEqual(len(self.sends()), 1)
        journal = json.loads((self.adapter_state / "journal.json").read_text(encoding="utf-8"))
        self.assertEqual(journal["sends"]["evt-proc"]["state"], "sent")

    def test_two_processes_keep_both_event_ids(self) -> None:
        env = os.environ.copy()
        env.update(self.env)
        env["FAKE_IMSG_SLEEP"] = "0.3"
        env["PYTHONPATH"] = str(ROOT)
        procs = []
        for event_id in ("evt-a", "evt-b"):
            worker = (
                "from imsg_broker.adapter import open_adapter\n"
                "adapter = open_adapter()\n"
                f"adapter.send({event_id!r}, 'mailto:peer@example.com', 'hello')\n"
            )
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-c", worker],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            )
        outputs = [proc.communicate(timeout=15) for proc in procs]
        self.assertEqual([proc.returncode for proc in procs], [0, 0], outputs)
        self.assertEqual(len(self.sends()), 2)
        journal = json.loads((self.adapter_state / "journal.json").read_text(encoding="utf-8"))
        self.assertEqual(journal["sends"]["evt-a"]["state"], "sent")
        self.assertEqual(journal["sends"]["evt-b"]["state"], "sent")

    def test_kill9_during_send_is_unknown(self) -> None:
        env_hold = dict(self.env)
        env_hold["FAKE_IMSG_HOLD_SEND"] = "1"
        adapter = open_adapter(env_hold)
        errors: list[BaseException] = []

        def run_send() -> None:
            try:
                adapter.send("evt-kill", PEER, SECRET_TEXT)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        thread = threading.Thread(target=run_send)
        with mock.patch.dict(os.environ, {"FAKE_IMSG_HOLD_SEND": "1"}):
            thread.start()
            pid_path = self.fake_dir / "hold.pid"
            deadline = time.time() + 5
            while time.time() < deadline and not pid_path.exists():
                time.sleep(0.05)
            self.assertTrue(pid_path.exists())
            os.kill(int(pid_path.read_text(encoding="utf-8")), signal.SIGKILL)
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertTrue(errors)
        self.assertEqual(adapter.status("evt-kill").state, "unknown")
        with self.assertRaises(SendUnknown):
            adapter.send("evt-kill", PEER, SECRET_TEXT)
        self.assertEqual(self.sends(), [])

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
