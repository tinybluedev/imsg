# SPDX-License-Identifier: LicenseRef-MITNC-1.0
#
# Copyright (c) 2026 Rasty Turek
#
# This file is part of a derivative work of imsg. It is licensed under the
# MIT + NO CLAUDE License (MITNC-1.0). The copyright notice, this permission
# notice, and Section 2 (NO CLAUDE EXCLUSION) from LICENSE shall be included
# in all copies or substantial portions of the Work. See LICENSE and NOTICE
# in this repository and in this folder.

"""CLI for the optional adapter. Message text is read from stdin, never argv."""

from __future__ import annotations

import argparse
import json
import sys

from .adapter import open_adapter
from .errors import AdapterError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="imsg_broker")
    sub = parser.add_subparsers(dest="cmd", required=True)
    send = sub.add_parser("send")
    send.add_argument("--event-id", required=True)
    send.add_argument("--handle", required=True)
    sub.add_parser("poll")
    status = sub.add_parser("status")
    status.add_argument("--event-id", required=True)
    args = parser.parse_args(argv)

    try:
        adapter = open_adapter()
        if args.cmd == "send":
            text = sys.stdin.read()
            result = adapter.send(args.event_id, args.handle, text)
            json.dump(
                {"event_id": result.event_id, "state": result.state, "guid": result.guid},
                sys.stdout,
            )
            sys.stdout.write("\n")
            return 0
        if args.cmd == "poll":
            events = adapter.poll()
            json.dump(
                [
                    {
                        "incoming_id": ev.incoming_id,
                        "kind": ev.kind,
                        "wake_for": ev.wake_for,
                    }
                    for ev in events
                ],
                sys.stdout,
            )
            sys.stdout.write("\n")
            return 0
        if args.cmd == "status":
            result = adapter.status(args.event_id)
            json.dump(
                {"event_id": result.event_id, "state": result.state, "guid": result.guid},
                sys.stdout,
            )
            sys.stdout.write("\n")
            return 0
        raise AdapterError("unknown command")
    except AdapterError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
