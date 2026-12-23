# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Optional imsg transport adapter. Off unless IMSG_ADAPTER_ENABLED is set."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

from .config import AdapterConfig, load_config, normalize_handle
from .errors import (
    AdapterDisabled,
    ChildFailed,
    ChildTimeout,
    NoRegisteredIdentity,
    NotAllowlisted,
    SendUnknown,
)
from .journal import Journal
from .parse import parse_listen, parse_sent_guid, wake_event_id
from .runner import run_imsg

log = logging.getLogger("imsg_broker")

IDENTITY_FILES = (
    "ids_cert.der",
    "ids_key.der",
    "ngm_identity.json",
    "push_identity.json",
)

CrashHook = Callable[[str], None]


@dataclass
class SendResult:
    event_id: str
    state: str
    guid: str | None = None


@dataclass
class IncomingEvent:
    incoming_id: str
    kind: str
    text: str | None = None
    sender: str | None = None
    wake_for: str | None = None


@dataclass
class Metrics:
    sends_accepted: int = 0
    sends_sent: int = 0
    sends_unknown: int = 0
    incoming_handed: int = 0
    incoming_dropped: int = 0
    deliveries: int = 0
    wakes: int = 0
    duplicates: int = 0

    def snapshot(self) -> dict[str, int]:
        return {
            "sends_accepted": self.sends_accepted,
            "sends_sent": self.sends_sent,
            "sends_unknown": self.sends_unknown,
            "incoming_handed": self.incoming_handed,
            "incoming_dropped": self.incoming_dropped,
            "deliveries": self.deliveries,
            "wakes": self.wakes,
            "duplicates": self.duplicates,
        }


class DisabledAdapter:
    """Inert adapter used when the feature flag is off or malformed."""

    enabled = False

    def send(self, event_id: str, handle: str, text: str) -> SendResult:
        raise AdapterDisabled("adapter is off")

    def poll(self) -> list[IncomingEvent]:
        raise AdapterDisabled("adapter is off")

    def status(self, event_id: str) -> SendResult:
        raise AdapterDisabled("adapter is off")

    def metrics(self) -> dict[str, int]:
        return Metrics().snapshot()


class Adapter:
    enabled = True

    def __init__(
        self,
        config: AdapterConfig,
        crash_hook: CrashHook | None = None,
    ) -> None:
        self.config = config
        self.crash_hook = crash_hook
        self.metrics_state = Metrics()
        if not config.adapter_state_dir:
            raise NoRegisteredIdentity("no registered identity")
        self._require_identity()
        self.journal = Journal(config.adapter_state_dir)

    def _require_identity(self) -> None:
        state = self.config.imsg_state_dir
        if not state:
            raise NoRegisteredIdentity("no registered identity")
        root = Path(state)
        missing = [name for name in IDENTITY_FILES if not (root / name).is_file()]
        if missing:
            raise NoRegisteredIdentity("no registered identity")

    def _child_env(self) -> dict[str, str]:
        env: dict[str, str] = {}
        if self.config.imsg_state_dir:
            env["IMSG_STATE_DIR"] = self.config.imsg_state_dir
        return env

    def _mark_unknown(self, event_id: str) -> None:
        self.journal.put_send(event_id, "unknown")
        self.metrics_state.sends_unknown += 1

    def send(self, event_id: str, handle: str, text: str) -> SendResult:
        if not event_id or not event_id.strip():
            raise ChildFailed("missing event id")
        event_id = event_id.strip()
        with self.journal.exclusive():
            existing = self.journal.get_send(event_id)
            if existing:
                self.metrics_state.duplicates += 1
                state = existing["state"]
                if state in {"unknown", "accepted", "in_flight"}:
                    if state != "unknown":
                        self._mark_unknown(event_id)
                    else:
                        self.metrics_state.sends_unknown += 1
                    raise SendUnknown("send outcome unknown")
                return SendResult(
                    event_id=event_id, state=state, guid=existing.get("guid")
                )

            if not self.config.allows(handle):
                raise NotAllowlisted("handle is not allowlisted")

            self.journal.put_send(event_id, "accepted")
            self.metrics_state.sends_accepted += 1
            log.info("send accepted event_id=%s", event_id)
            self.journal.put_send(event_id, "in_flight")
            if self.crash_hook:
                self.crash_hook("after_in_flight")

            try:
                proc = run_imsg(
                    self.config.imsg_bin,
                    ["send", normalize_handle(handle), "--stdin"],
                    self.config.timeout_secs,
                    env=self._child_env(),
                    stdin_text=text,
                )
            except (ChildTimeout, ChildFailed):
                self._mark_unknown(event_id)
                raise
            if self.crash_hook:
                self.crash_hook("after_send")
            if proc.returncode != 0:
                self._mark_unknown(event_id)
                raise ChildFailed("imsg send failed")
            guid = parse_sent_guid(proc.stdout)
            if not guid:
                self._mark_unknown(event_id)
                raise ChildFailed("imsg send failed")
            self.journal.put_send(event_id, "sent", guid=guid)
            self.metrics_state.sends_sent += 1
            log.info("send sent event_id=%s", event_id)
            return SendResult(event_id=event_id, state="sent", guid=guid)

    def poll(self) -> list[IncomingEvent]:
        proc = run_imsg(
            self.config.imsg_bin,
            [
                "listen",
                "--interval",
                "1",
                "--duration",
                str(self.config.listen_secs),
                "--json-events",
            ],
            self.config.timeout_secs,
            env=self._child_env(),
        )
        if proc.returncode != 0:
            raise ChildFailed("imsg listen failed")
        messages, receipts = parse_listen(proc.stdout)
        handed: list[IncomingEvent] = []

        with self.journal.exclusive():
            for receipt in receipts:
                event_id = self.journal.find_send_by_guid(receipt.guid)
                if not event_id:
                    continue
                rec = self.journal.get_send(event_id)
                if rec and rec["state"] in {"sent", "delivered"}:
                    if rec["state"] != "delivered":
                        self.journal.put_send(event_id, "delivered", guid=receipt.guid)
                        self.metrics_state.deliveries += 1
                        log.info("delivery event_id=%s", event_id)

            for msg in messages:
                if self.journal.incoming_seen(msg.guid):
                    self.metrics_state.duplicates += 1
                    continue
                if not self.config.allows(msg.sender):
                    self.journal.mark_incoming(msg.guid, "dropped")
                    self.metrics_state.incoming_dropped += 1
                    log.info("incoming dropped")
                    continue
                wake_for = wake_event_id(msg.text)
                if wake_for and self.journal.get_send(wake_for):
                    rec = self.journal.get_send(wake_for)
                    guid = rec.get("guid") if rec else None
                    self.journal.put_send(wake_for, "wake", guid=guid)
                    self.metrics_state.wakes += 1
                    self.journal.mark_incoming(msg.guid, "wake")
                    self.metrics_state.incoming_handed += 1
                    log.info("wake receipt event_id=%s", wake_for)
                    handed.append(
                        IncomingEvent(
                            incoming_id=msg.guid,
                            kind="wake",
                            text=msg.text,
                            sender=msg.sender,
                            wake_for=wake_for,
                        )
                    )
                    continue
                self.journal.mark_incoming(msg.guid, "message")
                self.metrics_state.incoming_handed += 1
                log.info("incoming handed incoming_id=%s", msg.guid)
                handed.append(
                    IncomingEvent(
                        incoming_id=msg.guid,
                        kind="message",
                        text=msg.text,
                        sender=msg.sender,
                    )
                )
        return handed

    def status(self, event_id: str) -> SendResult:
        with self.journal.exclusive():
            rec = self.journal.get_send(event_id)
            if not rec:
                raise ChildFailed("unknown event id")
            return SendResult(event_id=event_id, state=rec["state"], guid=rec.get("guid"))

    def metrics(self) -> dict[str, int]:
        return self.metrics_state.snapshot()


def open_adapter(
    env: Mapping[str, str] | None = None,
    crash_hook: CrashHook | None = None,
) -> DisabledAdapter | Adapter:
    """Open the adapter. Flag off or malformed: no process, connection, or account read."""
    config = load_config(env)
    if not config.enabled:
        return DisabledAdapter()
    return Adapter(config, crash_hook=crash_hook)
