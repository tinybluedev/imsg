# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Parse imsg CLI stdout. Only escaped JSON event records are trusted."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

SENT_RE = re.compile(r"^sent guid=(?P<guid>\S+)")
WAKE_RE = re.compile(r"\[\[imsg-event:(?P<event_id>[A-Za-z0-9._:-]+)\]\]")


@dataclass(frozen=True)
class IncomingMessage:
    sender: str
    guid: str
    text: str


@dataclass(frozen=True)
class DeliveryReceipt:
    guid: str


def parse_sent_guid(stdout: str) -> str | None:
    for line in stdout.splitlines():
        match = SENT_RE.match(line.strip())
        if match:
            return match.group("guid")
    return None


def parse_listen(stdout: str) -> tuple[list[IncomingMessage], list[DeliveryReceipt]]:
    """Parse one JSON object per line. Human-readable lines are ignored."""
    messages: list[IncomingMessage] = []
    receipts: list[DeliveryReceipt] = []
    for raw in stdout.splitlines():
        line = raw.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        kind = obj.get("type")
        if kind == "msg":
            sender = obj.get("sender")
            guid = obj.get("guid")
            text = obj.get("text")
            if isinstance(sender, str) and isinstance(guid, str) and isinstance(text, str):
                messages.append(IncomingMessage(sender=sender, guid=guid, text=text))
            continue
        if kind == "delivered":
            guid = obj.get("guid")
            if isinstance(guid, str) and guid:
                receipts.append(DeliveryReceipt(guid=guid))
    return messages, receipts


def wake_event_id(text: str) -> str | None:
    match = WAKE_RE.search(text)
    if match:
        return match.group("event_id")
    return None
