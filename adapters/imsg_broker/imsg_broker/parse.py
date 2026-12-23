# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""Parse imsg CLI stdout. Parsed handles and text stay in memory only."""

from __future__ import annotations

import re
from dataclasses import dataclass

MSG_RE = re.compile(
    r"^\[msg\] (?P<sender>.+?) \((?P<guid>[^,]+), verified=(?P<verified>[^,]+), "
    r"attachments=(?P<attachments>\d+)\): (?P<text>.*)$"
)
DELIVERED_RE = re.compile(
    r"^\[delivered\] uuid=(?:Some\(\"(?P<guid1>[^\"]+)\"\)|(?P<guid2>\S+))"
)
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
    messages: list[IncomingMessage] = []
    receipts: list[DeliveryReceipt] = []
    for raw in stdout.splitlines():
        line = raw.strip()
        msg = MSG_RE.match(line)
        if msg:
            messages.append(
                IncomingMessage(
                    sender=msg.group("sender"),
                    guid=msg.group("guid"),
                    text=msg.group("text"),
                )
            )
            continue
        delivered = DELIVERED_RE.match(line)
        if delivered:
            guid = delivered.group("guid1") or delivered.group("guid2")
            if guid:
                receipts.append(DeliveryReceipt(guid=guid))
    return messages, receipts


def wake_event_id(text: str) -> str | None:
    match = WAKE_RE.search(text)
    if match:
        return match.group("event_id")
    return None
